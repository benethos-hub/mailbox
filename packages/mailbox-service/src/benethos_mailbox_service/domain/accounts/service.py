"""Connected accounts: create, change, verify, delete, under the caller's
rights. The live adapter of each is ``adapters``, what settings and
credentials must pass ``checks``."""

from __future__ import annotations

import builtins
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import SecretStr

# Named apart from a secret of its own.
from benethos_mailbox_common.values import secret as secret_values

from ...common.hosts import address_problem
from ...common.locks import KeyedLocks
from ...data.models import Abilities, Account, AccountStatus, Page, ProviderType
from ...data.protocols import HostCheck, Tokens
from ...data.providers import (
    ProviderSettings,
    Reads,
    ServerNames,
    settings_defaults,
)
from ...data.secrets import CredentialVault
from ...data.storage import AccountRepository, IdempotencyRepository
from ...errors import BadRequestError, NotSupportedError
from .. import paging
from ..activity import ActivityLog, Actor
from ..activity import accounts as said
from ..changes import ChangeFeed
from ..rights import Access
from . import abilities
from .adapters import Adapters
from .checks import (
    AccountChecks,
    merge_settings,
    moved_to,
    named_to_store,
    no_secrets_in,
    one_line_name,
    pending,
    settings_to_store,
    what_changed,
)

BY_ADDRESS = paging.Order[Account]("ac_", lambda a: (a.email.casefold(), a.id))


@dataclass(frozen=True, slots=True)
class AccountHooks:
    """Who hears of an account. ``on_delete`` of one deleted, with its id:
    the sync forgets its state there. ``on_remove`` of one deleted, with
    the caller and its id, in the same atomic step: the grants of users
    and roles and the account lists of webhooks forget it there.
    ``on_connect`` of one connected, with the caller and its id: the
    caller gets ``accounts.manage`` there. ``on_ready`` of one connected,
    changed or verified, with its id: the sync worker takes it up at
    once. ``check_host`` checks a host a user typed before anything
    connects to it."""

    on_delete: Callable[[str], None] | None = None
    on_remove: Callable[[Access, str], None] | None = None
    on_connect: Callable[[Access, str], None] | None = None
    on_ready: Callable[[str], None] | None = None
    check_host: HostCheck | None = None


NO_HOOKS = AccountHooks()

# How many of the newest mails ``server_names`` reads.
NEWEST_MAILS = 10


@dataclass(frozen=True, slots=True)
class SeenName:
    """A receiving server's name as the newest mails carry it: in
    ``count`` of the mails read, and in ``top`` of them as the topmost
    entry."""

    id: str
    count: int
    top: int


@dataclass(frozen=True, slots=True)
class SeenNames:
    """The names of the newest mails, and how many ``mails`` were read."""

    mails: int
    names: tuple[SeenName, ...]


@dataclass(frozen=True, slots=True)
class Rename:
    """A new display name of an account, None to take it off."""

    display_name: str | None


class AccountService:
    """Records live in the repository, credentials in the vault, the live
    adapters in ``adapters``. Every method checks the caller's right.
    ``offered`` are the kinds of account that can be connected, None for
    every kind, or a function that answers them at each connection.
    Accounts of other kinds connected before keep working."""

    def __init__(
        self,
        repository: AccountRepository,
        vault: CredentialVault,
        adapters: Adapters,
        hooks: AccountHooks = NO_HOOKS,
        idempotency: IdempotencyRepository | None = None,
        changes: ChangeFeed | None = None,
        activity: ActivityLog | None = None,
        offered: Iterable[ProviderType]
        | Callable[[], frozenset[ProviderType] | None]
        | None = None,
    ) -> None:
        self._repository = repository
        self._activity = activity or ActivityLog()
        if callable(offered):
            self._offered = offered
        else:
            fixed = frozenset(offered) if offered is not None else None
            self._offered = lambda: fixed
        self._vault = vault
        self._adapters = adapters
        self._on_delete = hooks.on_delete
        self._changing: KeyedLocks[str] = KeyedLocks()
        self._on_remove = hooks.on_remove
        self._on_connect = hooks.on_connect
        self._on_ready = hooks.on_ready
        self._idempotency = idempotency
        self._changes = changes
        self._checks = AccountChecks(adapters, hooks.check_host)

    def list(
        self,
        access: Access,
        *,
        may: str | None = None,
        address: str | None = None,
        provider: ProviderType | None = None,
        status: AccountStatus | None = None,
    ) -> builtins.list[Account]:
        """The accounts the caller may list. With ``may``, those it may do
        that operation on as well. The others narrow the list: a part of
        the address regardless of case, the provider, the status."""
        wanted = (address or "").casefold()
        return [
            self._as_seen(access, account)
            for account in self._repository.list()
            if access.allows("list_accounts", account.id)
            and (may is None or access.allows(may, account.id))
            and wanted in account.email.casefold()
            and (provider is None or account.provider is provider)
            and (status is None or account.status is status)
        ]

    def every(self, access: Access) -> builtins.list[Account]:
        """Every account, for the figures of the service, whatever the
        caller's grants reach."""
        access.require("get_metrics")
        return self._repository.list()

    def page(
        self,
        access: Access,
        *,
        limit: int,
        cursor: str | None = None,
        address: str | None = None,
        provider: ProviderType | None = None,
        status: AccountStatus | None = None,
    ) -> Page[Account]:
        """A page of ``list``, by address regardless of case."""
        found = self.list(access, address=address, provider=provider, status=status)
        return paging.page(found, BY_ADDRESS, limit=limit, cursor=cursor)

    def get(self, access: Access, account_id: str) -> Account:
        access.require("get_account", account_id)
        return self._as_seen(access, self._repository.get(account_id))

    def visible(self, access: Access, account_id: str) -> Account:
        """The account as whoever may do anything on it sees it, as in
        ``/v1/me``: whoever may only write drafts there sees its address."""
        if not access.operations_on(account_id):
            access.require("get_account", account_id)
        return self._as_seen(access, self._repository.get(account_id))

    async def create(
        self,
        access: Access,
        provider: ProviderType,
        email: str,
        display_name: str | None = None,
        settings: ProviderSettings | None = None,
        credentials: Mapping[str, SecretStr] | None = None,
        signed_in: Tokens | None = None,
    ) -> Account:
        """Verify, then store: nothing is kept unless the provider accepts the
        credential. ``signed_in``: the tokens of an OAuth sign-in, used for
        the check instead of a refresh."""
        access.require("create_account")
        self.require_offered(provider)
        settings_to_store(settings)
        no_secrets_in(settings)
        named_to_store(credentials)
        settings = {**settings_defaults(provider, email), **(settings or {})}
        secrets = dict(credentials or {})
        failed = self._activity.on_failure(
            lambda exc: said.ConnectFailed(
                by=Actor.of(access),
                address=email,
                provider=provider.value,
                error=exc,
            )
        )
        with failed:
            problem = address_problem(email)
            if problem is not None:
                raise BadRequestError(problem)
            one_line_name(display_name)
            await self._checks.hosts(provider, settings)
            if secrets:
                self._vault.require_ready()
            # A throwaway adapter that reads the credential from the
            # request. An unsupported provider or bad settings fail here,
            # before anything is stored.
            found = await self._checks.login(
                provider,
                settings,
                lambda field: pending(secrets, field),
                secrets,
                signed_in,
            )
        account = Account(
            id=secret_values.new_id("acc"),
            provider=provider,
            email=email,
            display_name=display_name,
        )
        host = settings.get("host")
        with self._activity.atomic():
            self._repository.add(account, dict(settings))
            self._repository.set_abilities(account.id, found)
            try:
                for field, value in secrets.items():
                    self._vault.store(account.id, field, value)
            except BaseException:
                # A store without transactions keeps no half account either.
                self._vault.delete(account.id)
                self._repository.delete(account.id)
                raise
            self._activity.record(
                said.AccountConnected(
                    by=Actor.of(access),
                    account=account,
                    host=host if isinstance(host, str) else None,
                )
            )
            if self._on_connect is not None:
                self._on_connect(access, account.id)
        self._ready(account.id)
        return self._as_seen(access, self._repository.get(account.id))

    async def update(
        self,
        access: Access,
        account_id: str,
        *,
        rename: Rename | None = None,
        settings: Mapping[str, str | int | bool | None] | None = None,
        credentials: Mapping[str, SecretStr] | None = None,
        signed_in: Tokens | None = None,
    ) -> Account:
        """Change the display name (``rename``), settings (``None`` removes
        one) or credentials. A change of settings or credentials logs in first, as on
        create: nothing is stored unless the provider accepts it. Settings
        sent as they are stored change nothing and log in nowhere."""
        access.require("update_account", account_id)
        settings_to_store(settings)
        no_secrets_in(settings)
        named_to_store(credentials)
        if rename is not None:
            one_line_name(rename.display_name)
        # Read, checked with a login and written: one change at a time, or the
        # slower one writes back what it read before the other.
        async with self._changing.get(account_id):
            account = self._repository.get(account_id)
            defaults = settings_defaults(account.provider, account.email)
            before = {**defaults, **self._repository.settings(account_id)}
            merged = merge_settings(before, defaults, settings or {})
            changed = merged != before
            secrets = dict(credentials or {})
            found = await self._check_update(
                account, before, merged, secrets, signed_in
            )
            what = what_changed(account, rename, changed, secrets)
            if rename is not None:
                account = account.model_copy(
                    update={"display_name": rename.display_name}
                )
            # The live adapter still has the old settings: the next use builds
            # a new one. It loses its way to the credential before a new one
            # is stored, or it could log in with that at the old server.
            replaced = changed or bool(secrets)
            left = self._adapters.detach(account_id) if replaced else []
            try:
                self._store_update(access, account, merged, secrets, what)
                if found is not None:
                    self._adapters.keep(account_id, found)
            finally:
                await self._adapters.close_all(left)
            if replaced:
                self._adapters.set_status(account_id, AccountStatus.CONNECTED)
                self._ready(account_id)
            return self._as_seen(access, self._repository.get(account_id))

    async def _check_update(
        self,
        account: Account,
        before: dict[str, str | int | bool],
        merged: dict[str, str | int | bool],
        secrets: dict[str, SecretStr],
        signed_in: Tokens | None,
    ) -> Abilities | None:
        """Log in with the changed settings and credentials before anything
        is stored, as on create. What the account can do with them, where
        it logged in. A stored credential goes to no server the settings
        did not name before: a new one needs every credential again."""
        changed = merged != before
        # An OAuth probe may hand back a refresh token to store.
        if secrets or self.signs_in_with_oauth(account.provider):
            self._vault.require_ready()
        if changed:
            await self._checks.hosts(account.provider, merged)
        if not changed and not secrets:
            return None
        moved = moved_to(account.provider, before, merged)
        if moved is not None:
            stored = [c.field for c in self._vault.info(account.id)]
            for field in stored:
                if field not in secrets:
                    raise BadRequestError(
                        f"the server of {moved}, by its host, port or security, "
                        f"is new: name the credential "
                        f"{field} again, "
                        "a stored one goes to no other server"
                    )

        def read(field: str) -> SecretStr:
            if field in secrets or moved is not None:
                return pending(secrets, field)
            return self._vault.read(account.id, field)

        return await self._checks.login(
            account.provider, merged, read, secrets, signed_in
        )

    def _store_update(
        self,
        access: Access,
        account: Account,
        merged: dict[str, str | int | bool],
        secrets: dict[str, SecretStr],
        what: Sequence[str],
    ) -> None:
        # The credentials first: a record that names settings the stored
        # credentials do not match would be a broken account, the reverse
        # only a credential the next probe confirms again.
        with self._activity.atomic():
            for field, secret in secrets.items():
                self._vault.store(account.id, field, secret)
            self._repository.update(account, merged)
            if what:
                self._activity.record(
                    said.AccountChanged(
                        by=Actor.of(access), account=account, changed=tuple(what)
                    )
                )

    async def server_names(self, access: Access, account_id: str) -> SeenNames:
        """The names receiving servers wrote into the newest mails of the
        inbox, for whoever may change the account to choose its own server
        from. Those most often on top come first: a server adds its entry
        on top, one a mail brought along stands below. Nothing read and
        no names where the account names its server itself, as Gmail and
        Microsoft do. The
        service never sets one: a mail can carry any name. It needs its own
        right and that to change the account."""
        access.require("list_server_names", account_id)
        access.require("update_account", account_id)

        async def read(adapter: Reads) -> builtins.list[builtins.list[str | None]]:
            if not isinstance(adapter, ServerNames):
                return []
            return await adapter.authserv_ids(NEWEST_MAILS)

        mails = await self._adapters.call(account_id, read)
        counts = Counter(name for names in mails for name in {n for n in names if n})
        tops = Counter(names[0] for names in mails if names and names[0])
        order = sorted(counts, key=lambda n: (-tops[n], -counts[n], n))
        return SeenNames(
            len(mails), tuple(SeenName(n, counts[n], tops[n]) for n in order)
        )

    async def verify(self, access: Access, account_id: str) -> Account:
        """Log in afresh, e.g. after the credential was changed at the
        provider. Clears a rejected login and updates the status."""
        access.require("verify_account", account_id)
        await self._adapters.call(account_id, lambda p: p.verify())
        # What the server offers may have changed with it (UNIFORM R4).
        await self._adapters.learn(account_id)
        account = self._repository.get(account_id)
        self._activity.record(
            said.AccountVerified(by=Actor.of(access), account=account)
        )
        # A rejected login left the account alone until now.
        self._ready(account_id)
        return self._as_seen(access, account)

    async def delete(self, access: Access, account_id: str) -> None:
        access.require("delete_account", account_id)
        account = self._repository.get(account_id)
        left = self._adapters.detach(account_id)
        try:
            self._remove(access, account)
        finally:
            await self._adapters.close_all(left)

    def _remove(self, access: Access, account: Account) -> None:
        account_id = account.id
        with self._activity.atomic():
            self._vault.delete(account_id)
            if self._on_delete is not None:
                self._on_delete(account_id)
            if self._on_remove is not None:
                self._on_remove(access, account_id)
            if self._idempotency is not None:
                self._idempotency.forget_account(account_id)
            if self._changes is not None:
                self._changes.forget_account(account_id)
            self._repository.delete(account_id)
            self._activity.record(
                said.AccountRemoved(by=Actor.of(access), account=account)
            )

    def _ready(self, account_id: str) -> None:
        if self._on_ready is not None:
            self._on_ready(account_id)

    def require_offered(self, provider: ProviderType) -> None:
        """Refuse a provider this deployment does not connect."""
        if not self.offers(provider):
            raise NotSupportedError(
                f"{provider} accounts cannot be connected in this deployment"
            )

    def offers(self, provider: ProviderType) -> bool:
        """Whether accounts of this kind can be connected here."""
        offered = self._offered()
        return offered is None or provider in offered

    def signs_in_with_oauth(self, provider: ProviderType) -> bool:
        """Whether accounts of ``provider`` connect through an OAuth app of
        this deployment."""
        return self._adapters.signs_in_with_oauth(provider)

    def _as_seen(self, access: Access, account: Account) -> Account:
        """The account as the caller sees it: which credentials are stored,
        its settings, and the operations the caller can run there."""
        return account.model_copy(
            update={
                "credentials": self._vault.info(account.id),
                "settings": self._repository.settings(account.id),
                "operations": abilities.operations(
                    access.operations_on(account.id), abilities.of_account(account)
                ),
            }
        )
