"""The settings changed on the page (docs/mailbox-service/concept/settings.md
7.10): a yes or no switched, a number set, one of its values chosen, an
entry of a list added or removed, a setting set back to its default or
taken from the configuration, the import. The app of a provider in a
dialog of its own: changed, removed or taken from the configuration as
a whole.

A change of a setting whose entry in the register says ``confirm`` is
confirmed with the password once more and, where the user has one, the
second factor, whichever way it goes. The import always is. A change of
another setting asks in a dialog of the page alone. ``asks_proof`` is
the one place that decides.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...config import Settings
from ...data.models import ProviderType
from ...errors import BadRequestError, ConflictError
from ..activity import Actor
from ..auth import Answer, AuthService
from ..rights import Access
from .apps import (
    PROVIDERS,
    client_id_of,
    differing,
    named_app,
    names_of,
    secret_of,
    tenant_of,
)
from .kinds import choices_of, setting_kind
from .live import Imported, LiveSettings
from .probe import SecretProbe, Tried
from .register import CHANGEABLE, ENTRIES, NOT_SHOWN
from .values import IN_STEP, default_of, taken

# The name ``asks_proof`` knows the import by.
IMPORT = "import"

# The changeable settings that add to the configuration.
_ADDS = frozenset(name for name in CHANGEABLE if ENTRIES[name].adds)


def asks_proof(name: str) -> bool:
    """Whether a change of ``name``, or the import, is confirmed with the
    password and the second factor."""
    return name == IMPORT or ENTRIES[name].confirm


def _one_by_one() -> frozenset[str]:
    """The settings changed here one by one: the apps change as a whole,
    in a dialog of their own."""
    return CHANGEABLE - NOT_SHOWN - IN_STEP


@dataclass(frozen=True, slots=True)
class Proof:
    """The password once more, and a code or the browser's answer to a
    passkey challenge where the user has a second factor."""

    password: str = ""
    code: str = ""
    answer: Answer | None = None


@dataclass(frozen=True, slots=True)
class Offered:
    """What the page offers for one changeable setting. ``confirm``: each
    step asks for the password once more. ``switch``: a yes or no
    switched. ``number``: a number set. ``choices``: the values one is
    chosen from, empty for another kind. ``listed``: entries added and
    removed. ``reset``: back to the default, not when it is there.
    ``take``: the value the configuration names, not when it names none
    or the same."""

    confirm: bool
    switch: bool
    number: bool
    choices: tuple[str, ...]
    listed: bool
    reset: bool
    take: bool


@dataclass(frozen=True, slots=True)
class AppChanged:
    """What a change of an app did with its new secret: ``tried`` on an
    account of the provider, which took it, ``untried``, or None for a
    change that named no secret."""

    tried: Tried | None


@dataclass(frozen=True, slots=True)
class AppTaken:
    """What taking the app of a provider leaves: ``outside``, where the
    configuration still holds its secret, for the operator to remove it
    there."""

    outside: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AppOffered:
    """What the page offers for the app of a provider. ``client_id`` and
    ``tenant`` as they apply, the tenant None for an app without one.
    ``secret``: one is set. ``accounts``: the accounts of the provider,
    of every user, that a new client id, another tenant or a removal
    asks to connect again. ``remove``: an app of the operator is set.
    ``take``: the configuration names another app."""

    step: str
    client_id: str | None
    tenant: str | None
    secret: bool
    accounts: int
    remove: bool
    take: bool


@dataclass(frozen=True, slots=True)
class Changing:
    """What the page offers a caller who may change the settings.
    ``offered``: by the name of each setting changed here. ``others``: the
    settings an import would take over another stored value, while the
    configuration is the source. ``needs_code``: a confirmation asks for
    a code or a passkey of the second factor as well."""

    offered: dict[str, Offered]
    others: tuple[str, ...]
    needs_code: bool
    apps: dict[str, AppOffered] = field(default_factory=dict)


class Changes:
    """The changes of the page, on ``live``, confirmed through ``auth``."""

    def __init__(
        self,
        live: LiveSettings,
        auth: AuthService,
        accounts: Callable[[ProviderType], int] | None = None,
        probe: SecretProbe | None = None,
    ) -> None:
        """``accounts``: how many accounts of a provider there are, of
        every user. ``probe`` tries a new secret before it is written,
        without it a secret is written untried."""
        self._live = live
        self._auth = auth
        self._accounts = accounts
        self._probe = probe

    def offered(self) -> dict[str, Offered]:
        """For each changeable setting that is shown, what the page
        offers."""
        current = self._live.now().settings
        return {name: self._offered(current, name) for name in sorted(_one_by_one())}

    def changing(self, access: Access) -> Changing:
        """What the page offers ``access``."""
        imports = self._live.now().source == "configuration"
        return Changing(
            offered=self.offered(),
            others=self._live.import_others() if imports else (),
            needs_code=self._auth.has_second_factor(access.user_id),
            apps=self.apps(),
        )

    def apps(self) -> dict[str, AppOffered]:
        """For the app of each provider the database rules, what the page
        offers."""
        applied = self._live.now()
        if applied.source != "database":
            return {}
        return {
            step: self._app_offered(applied.settings, step)
            for step in PROVIDERS
            if taken(client_id_of(step), applied.rows)
        }

    async def set_app(
        self,
        access: Access,
        step: str,
        client_id: str,
        secret: str,
        tenant: str | None,
        proof: Proof,
    ) -> AppChanged:
        """The app of ``step`` as the dialog sends it: a client id, empty
        for none, a secret, empty to keep the one set for the same app,
        and for Microsoft who may sign in. A new secret is tried first."""
        self._app(step)
        changes: dict[str, Any] = {client_id_of(step): client_id.strip() or None}
        if secret.strip():
            changes[secret_of(step)] = secret.strip()
        named = tenant_of(step)
        if named is not None and tenant is not None:
            changes[named] = tenant.strip() or default_of(named)
        await self._confirm(access, client_id_of(step), proof)
        tried = await self.tried(step, changes)
        self._live.set_app(step, changes, Actor.of(access))
        return AppChanged(tried)

    async def tried(self, step: str, changes: dict[str, Any]) -> Tried | None:
        """Whether the provider took the secret ``changes`` name, None
        when they name none. Refuses one it refuses: ``SecretProbe``."""
        if changes.get(secret_of(step)) is None:
            return None
        after = self._live.app_after(step, changes)
        if self._probe is None:
            return "untried"
        return await self._probe.tried(step, self._live.current(), after)

    async def remove_app(self, access: Access, step: str, proof: Proof) -> None:
        self._app(step)
        await self._confirm(access, client_id_of(step), proof)
        self._live.reset_app(step, Actor.of(access))

    async def take_app(self, access: Access, step: str, proof: Proof) -> AppTaken:
        """The app the configuration names. Answers where it still holds
        the secret."""
        self._app(step)
        await self._confirm(access, client_id_of(step), proof)
        return AppTaken(self._live.take_app(step, Actor.of(access)))

    async def switch(self, access: Access, name: str, on: bool, proof: Proof) -> None:
        offered = self._known(name)
        if offered.listed:
            raise BadRequestError(f"{name} is a list: an entry is added or removed")
        if offered.number:
            raise BadRequestError(f"{name} is a number: it is set")
        await self._change(access, name, on, proof)

    async def set_number(
        self, access: Access, name: str, number: str, proof: Proof
    ) -> None:
        """``name`` set to ``number``, a text as the form sends it, held to
        the rules the start holds it to."""
        if not self._known(name).number:
            raise BadRequestError(f"{name} is no number")
        number = number.strip()
        if not number:
            raise BadRequestError("a number is not empty")
        await self._change(access, name, number, proof)

    async def choose(
        self, access: Access, name: str, choice: str, proof: Proof
    ) -> None:
        """``name`` set to ``choice``, one of the values it may take."""
        offered = self._known(name)
        if not offered.choices:
            raise BadRequestError(f"{name} is not chosen from values")
        if choice not in offered.choices:
            raise BadRequestError(f"{name} is one of {', '.join(offered.choices)}")
        await self._change(access, name, choice, proof)

    async def add(self, access: Access, name: str, entry: str, proof: Proof) -> None:
        self._listed(name)
        entry = entry.strip()
        if not entry:
            raise BadRequestError("an entry is not empty")
        current = list(getattr(self._live.newest(), name) or [])
        if entry in current:
            raise BadRequestError(f"{name} holds {entry} already")
        await self._change(access, name, [*current, entry], proof)

    async def remove(self, access: Access, name: str, entry: str, proof: Proof) -> None:
        self._listed(name)
        current = list(getattr(self._live.newest(), name) or [])
        if entry not in current:
            raise BadRequestError(f"{name} holds no {entry}")
        if name in _ADDS and entry in getattr(self._live.start, name):
            raise ConflictError(
                f"the configuration names {entry}: it changes there, with a restart"
            )
        await self._change(access, name, [e for e in current if e != entry], proof)

    async def reset(self, access: Access, name: str, proof: Proof) -> None:
        self._known(name)
        await self._confirm(access, name, proof)
        self._live.reset(name, Actor.of(access))

    async def take(self, access: Access, name: str, proof: Proof) -> None:
        self._known(name)
        await self._confirm(access, name, proof)
        self._live.take(name, Actor.of(access))

    async def import_settings(
        self, access: Access, proof: Proof, *, overwrite: bool
    ) -> Imported:
        await self._confirm(access, IMPORT, proof)
        return self._live.import_settings(Actor.of(access), overwrite=overwrite)

    async def _change(
        self, access: Access, name: str, after: Any, proof: Proof
    ) -> None:
        """``name`` set so that ``after`` applies."""
        await self._confirm(access, name, proof)
        if name in _ADDS:
            fixed = set(getattr(self._live.start, name))
            after = [entry for entry in after if entry not in fixed]
        self._live.set(name, after, Actor.of(access))

    def _known(self, name: str) -> Offered:
        """What the page offers for ``name``: a setting changed here."""
        if name not in _one_by_one():
            raise BadRequestError(f"{name} is no setting changed here")
        return self._offered(self._live.now().settings, name)

    def _app(self, step: str) -> None:
        """``step``: an app the page changes now."""
        if step not in self.apps():
            raise BadRequestError(f"the app {step} is not changed here")

    def _app_offered(self, settings: Settings, step: str) -> AppOffered:
        client_id = getattr(settings, client_id_of(step))
        named = tenant_of(step)
        tenant = getattr(settings, named) if named is not None else None
        secret = getattr(settings, secret_of(step)) is not None
        changed = client_id is not None or secret
        if named is not None:
            changed = changed or tenant != default_of(named)
        try:
            configured = named_app(self._live.start, names_of(step))
        except ConflictError:
            configured = None
        count = self._accounts(PROVIDERS[step]) if self._accounts else 0
        return AppOffered(
            step=step,
            client_id=client_id,
            tenant=tenant,
            secret=secret,
            accounts=count,
            remove=changed,
            take=configured is not None and bool(differing(settings, configured)),
        )

    def _listed(self, name: str) -> None:
        if not self._known(name).listed:
            raise BadRequestError(f"{name} is no list")

    async def _confirm(self, access: Access, name: str, proof: Proof) -> None:
        if asks_proof(name):
            await self._auth.reconfirm(access, proof.password, proof.code, proof.answer)

    def _offered(self, current: Settings, name: str) -> Offered:
        value = getattr(current, name)
        annotation = Settings.model_fields[name].annotation
        kind = setting_kind(annotation)
        listed = kind == "list"
        choices = choices_of(annotation) or ()
        default = self._default(name)
        named = self._live.configured(name)
        takes = named is not None and name not in _ADDS and named != value
        return Offered(
            confirm=asks_proof(name),
            switch=kind == "boolean",
            number=kind in ("integer", "number"),
            choices=choices,
            listed=listed,
            reset=default != value,
            take=takes,
        )

    def _default(self, name: str) -> Any:
        """What applies after ``name`` is set back to its default."""
        if name in _ADDS:
            return list(getattr(self._live.start, name))
        return default_of(name)
