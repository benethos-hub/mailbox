"""The live adapter of each account, and calls through it.

Records live in the repository, credentials in the vault. This holds the
one adapter per account, builds it on first use and keeps the account's
status in step with how each call went. It checks no rights: the services
that use it do, and hand it accounts the caller may act on.
"""

from __future__ import annotations

import builtins
import threading
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import TypeVar

from pydantic import SecretStr

from ...data.models import Abilities, Account, AccountStatus, Capability, ProviderType
from ...data.protocols import OAuthClient, RefreshingTokens, Tokens
from ...data.providers import (
    CredentialReader,
    ProviderFactory,
    ProviderSettings,
    Reads,
    TokenSource,
    build_provider,
)
from ...data.secrets import CredentialVault
from ...data.storage import AccountRepository
from ...errors import (
    AccountChangedError,
    MailboxServiceError,
    NotSupportedError,
    ProviderAuthError,
    ProviderUnavailableError,
)
from ..activity import SERVICE, Activity, ActivityLog
from ..activity import accounts as said
from ..changes import AccountNeedsSignIn, ChangeFeed
from .abilities import NOTHING, Needs, lacking

T = TypeVar("T")

# Seconds between two questions to a server after a refusal (``call``).
RELEARN_PAUSE = 60.0

# The credential of an OAuth account: its refresh token.
REFRESH_TOKEN = "refresh_token"


class _Credential:
    """One adapter's way to the credential of its account, from the vault
    and back. Ended before the account changes: an adapter that still has
    a step under way then gets no credential stored for another server,
    and stores none over it. A step reads in a worker thread, so a read
    and the end never cross."""

    def __init__(self, vault: CredentialVault, account_id: str) -> None:
        self._vault = vault
        self._account_id = account_id
        self._lock = threading.Lock()
        self._ended = False

    def read(self, field: str) -> SecretStr:
        with self._lock:
            self._check()
            return self._vault.read(self._account_id, field)

    def store_refresh(self, value: SecretStr) -> None:
        with self._lock:
            self._check()
            self._vault.store(self._account_id, REFRESH_TOKEN, value)

    def end(self) -> None:
        with self._lock:
            self._ended = True

    def _check(self) -> None:
        if self._ended:
            raise AccountChangedError


class Adapters:
    def __init__(
        self,
        repository: AccountRepository,
        vault: CredentialVault,
        provider_factory: ProviderFactory = build_provider,
        oauth: Mapping[ProviderType, OAuthClient] | None = None,
        changes: ChangeFeed | None = None,
        activity: ActivityLog | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repository = repository
        self._activity = activity or ActivityLog()
        # Hears when an account comes to need a new sign-in.
        self._changes = changes
        self._vault = vault
        self._provider_factory = provider_factory
        # The OAuth app of each provider that signs in with OAuth, where the
        # operator registered one: it follows the settings.
        self._oauth: Mapping[ProviderType, OAuthClient] = (
            oauth if oauth is not None else {}
        )
        self._providers: dict[str, Reads] = {}
        # The provider of each adapter and the OAuth client it was built
        # with: a use with another client of the provider's app takes the
        # adapter of that client.
        self._built: dict[str, tuple[ProviderType, OAuthClient | None]] = {}
        # The other adapters of an account, by the client each was built
        # with. A run that began before the app changed may still use one:
        # each client keeps its adapter until the account goes or the
        # service stops.
        self._others: dict[tuple[str, OAuthClient | None], Reads] = {}
        # The way of each adapter of an account to its credential.
        self._links: dict[str, list[_Credential]] = {}
        # The status as last read or written, so a call does not read the
        # record again to see whether it changed.
        self._status: dict[str, AccountStatus] = {}
        self._clock = clock
        # When each account's server was last asked again after a refusal.
        self._relearned: dict[str, float] = {}

    # --- the records, without a rights check ----------------------------------------

    def record(self, account_id: str) -> Account:
        return self._repository.get(account_id)

    def ids(self) -> builtins.list[str]:
        """Every account id. Callers filter by rights themselves."""
        return [account.id for account in self._repository.list()]

    def status(self, account_id: str) -> AccountStatus:
        status = self._status.get(account_id)
        if status is None:
            status = self._status[account_id] = self.record(account_id).status
        return status

    def set_status(
        self, account_id: str, status: AccountStatus, reason: str | None = None
    ) -> None:
        """A new status is stored and logged once, when it changes.
        ``reason``: the message of the failure that changed it."""
        if self.status(account_id) is not status:
            self._repository.set_status(account_id, status)
            self._status[account_id] = status
            if status is AccountStatus.NEEDS_REAUTH and self._changes is not None:
                self._changes.record(AccountNeedsSignIn(account_id))
            self._activity.record(self._flipped(account_id, status, reason))

    def _flipped(
        self, account_id: str, status: AccountStatus, reason: str | None
    ) -> Activity:
        account = self.record(account_id)
        if status is AccountStatus.NEEDS_REAUTH:
            return said.AccountNeedsSignIn(by=SERVICE, account=account, reason=reason)
        if status is AccountStatus.UNREACHABLE:
            return said.AccountUnreachable(by=SERVICE, account=account, reason=reason)
        return said.AccountReachable(by=SERVICE, account=account)

    def signs_in_with_oauth(self, provider: ProviderType) -> bool:
        """Whether accounts of ``provider`` connect through an OAuth app of
        this deployment."""
        return provider in self._oauth

    # --- the adapters ---------------------------------------------------------------

    def get(self, account_id: str) -> Reads:
        """The adapter of an account, built on first use after a restart,
        one to each OAuth client of its provider's app: the run in progress
        asks with the client of its state of the settings."""
        adapter = self._providers.get(account_id)
        if adapter is not None and self._app_changed(account_id):
            adapter = self._swapped(account_id)
        if adapter is None:
            account = self.record(account_id)
            link = _Credential(self._vault, account_id)
            adapter = self.build(
                account.provider,
                self._repository.settings(account_id),
                link.read,
                link.store_refresh,
                on_refresh=lambda: self._activity.record(
                    said.TokenRefreshed(by=SERVICE, account=account)
                ),
            )
            self._providers[account_id] = adapter
            self._links.setdefault(account_id, []).append(link)
            self._built[account_id] = (
                account.provider,
                self._oauth.get(account.provider),
            )
        return adapter

    def _app_changed(self, account_id: str) -> bool:
        built = self._built.get(account_id)
        if built is None:
            return False
        provider, client = built
        return self._oauth.get(provider) is not client

    def _swapped(self, account_id: str) -> Reads | None:
        """The adapter of the client the run asks with, in place of the one
        of another client, which is kept for it. None while there is none:
        a new client, which starts with a token source of its own."""
        provider, built_with = self._built.pop(account_id)
        self._others[(account_id, built_with)] = self._providers.pop(account_id)
        client = self._oauth.get(provider)
        adapter = self._others.pop((account_id, client), None)
        if adapter is not None:
            self._providers[account_id] = adapter
            self._built[account_id] = (provider, client)
        return adapter

    # --- what the account can do ----------------------------------------------------

    def stored(self, account_id: str) -> Abilities | None:
        """What the account can do, as stored. None until its server was
        asked once."""
        return self._repository.abilities(account_id)

    def has(self, account_id: str, capability: Capability) -> bool:
        """Whether the account can, as stored. False while unknown."""
        found = self.stored(account_id)
        return found is not None and found.has(capability)

    def stable_ids(self, account_id: str) -> bool:
        """Whether a message keeps its id when it is moved. Without it the
        domain keeps an id mapping."""
        return self.get(account_id).stable_ids

    async def abilities(self, account_id: str) -> Abilities:
        """What the account can do: as stored, or asked of its server once
        where nothing is stored yet, as for an account connected before."""
        found = self.stored(account_id)
        if found is None:
            found = await self.learn(account_id)
        return found

    async def require(self, account_id: str, wanted: Needs) -> None:
        """Refuse with ``501`` what the account cannot do, before its
        adapter is asked."""
        if wanted == NOTHING:
            return
        refused = lacking(await self.abilities(account_id), wanted)
        if refused is not None:
            raise refused

    async def learn(self, account_id: str) -> Abilities:
        """Ask the account's server what it can do now, and store it."""
        found = await self._called(account_id, lambda p: p.abilities())
        self.keep(account_id, found)
        return found

    def keep(self, account_id: str, found: Abilities) -> None:
        """Store what the server answered, and log a change once."""
        before = self.stored(account_id)
        if found == before:
            return
        self._repository.set_abilities(account_id, found)
        if before is not None:
            self._activity.record(
                said.AbilitiesChanged(
                    by=SERVICE,
                    account=self.record(account_id),
                    gained=tuple(
                        sorted(set(found.capabilities) - set(before.capabilities))
                    ),
                    lost=tuple(
                        sorted(set(before.capabilities) - set(found.capabilities))
                    ),
                )
            )

    # --- calls --------------------------------------------------------------------

    async def call(
        self, account_id: str, operation: Callable[[Reads], Awaitable[T]]
    ) -> T:
        """Run one operation on the account's adapter and record what it
        says about the account: a rejected login needs a new credential, an
        unreachable server is marked as such, and success clears both. An
        operation the adapter refuses with ``501``, although the stored
        abilities let it pass, has the server asked again (UNIFORM R4):
        it may have stopped offering something, such as IDLE. Once in
        ``RELEARN_PAUSE`` at most: a caller that asks for what an account
        cannot do, again and again, makes no round trips."""
        try:
            return await self._called(account_id, operation)
        except NotSupportedError:
            if self.stored(account_id) is not None:
                await self._relearn(account_id)
            raise

    async def _relearn(self, account_id: str) -> None:
        now = self._clock()
        last = self._relearned.get(account_id)
        if last is not None and now - last < RELEARN_PAUSE:
            return
        self._relearned[account_id] = now
        try:
            await self.learn(account_id)
        except MailboxServiceError:
            # The refusal is the answer. What the server can do is asked
            # again with the next refusal or verification.
            return

    async def _called(
        self, account_id: str, operation: Callable[[Reads], Awaitable[T]]
    ) -> T:
        adapter = self.get(account_id)

        def tell(status: AccountStatus, reason: str | None = None) -> None:
            # What the adapter of the settings before went through says
            # nothing about the account as it is now.
            if self._holds(account_id, adapter):
                self.set_status(account_id, status, reason)

        try:
            result = await operation(adapter)
        except ProviderAuthError as exc:
            tell(AccountStatus.NEEDS_REAUTH, exc.message)
            raise
        except ProviderUnavailableError as exc:
            tell(AccountStatus.UNREACHABLE, exc.message)
            raise
        tell(AccountStatus.CONNECTED)
        return result

    def _holds(self, account_id: str, adapter: Reads) -> bool:
        """Whether ``adapter`` is one of the account as it is now."""
        return self._providers.get(account_id) is adapter or any(
            kept is adapter
            for (owner, _), kept in self._others.items()
            if owner == account_id
        )

    def build(
        self,
        provider: ProviderType,
        settings: ProviderSettings,
        read: CredentialReader,
        store_refresh: Callable[[SecretStr], None],
        signed_in: Tokens | None = None,
        on_refresh: Callable[[], object] | None = None,
    ) -> Reads:
        """An adapter. For an OAuth provider it comes with a token source that
        keeps its access token valid and stores a new refresh token.
        ``signed_in``: the tokens of a sign-in just made, used before the
        first refresh. ``on_refresh`` hears of each refresh."""
        client = self._oauth.get(provider)
        if client is None:
            return self._provider_factory(provider, settings, read)
        tokens: TokenSource = RefreshingTokens(
            client,
            lambda: read(REFRESH_TOKEN),
            store_refresh,
            current=signed_in,
            on_refresh=on_refresh,
        )
        return self._provider_factory(provider, settings, read, tokens=tokens)

    async def refresh_with(self, account_id: str, client: OAuthClient) -> None:
        """One refresh of the account's token with ``client``, in place of
        the client of its provider's app: a new refresh token is stored as
        every refresh stores it, so a rotation is never lost. The account's
        status stays: a refusal is the caller's to read."""
        account = self.record(account_id)
        tokens = RefreshingTokens(
            client,
            lambda: self._vault.read(account_id, REFRESH_TOKEN),
            lambda value: self._vault.store(account_id, REFRESH_TOKEN, value),
            on_refresh=lambda: self._activity.record(
                said.TokenRefreshed(by=SERVICE, account=account)
            ),
        )
        await tokens.access_token()

    def detach(self, account_id: str) -> builtins.list[Reads]:
        """Forget the adapters and what is known of the account: the next
        use reads the record and builds a new one. Called before a change
        is stored: from here on none of them reads or stores a credential
        of the account. The adapters, for ``close_all``."""
        for link in self._links.pop(account_id, []):
            link.end()
        self._status.pop(account_id, None)
        self._relearned.pop(account_id, None)
        self._built.pop(account_id, None)
        adapters = [
            self._others.pop(kept)
            for kept in list(self._others)
            if kept[0] == account_id
        ]
        adapter = self._providers.pop(account_id, None)
        return [*adapters, *([adapter] if adapter is not None else [])]

    async def close_all(self, adapters: Iterable[Reads]) -> None:
        for adapter in adapters:
            await adapter.close()

    async def close(self) -> None:
        """Close every adapter, e.g. when the service stops."""
        adapters = [*self._providers.values(), *self._others.values()]
        self._providers, self._others = {}, {}
        self._built.clear()
        self._links.clear()
        self._status.clear()
        await self.close_all(adapters)
