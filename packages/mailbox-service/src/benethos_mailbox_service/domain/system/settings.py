"""The settings that apply (docs/mailbox-service/concept/settings.md): those
the service reads while it runs, in their groups, each with its value
and where it comes from, and two read at the start that are shown. The
other settings read at the start alone are in no answer. A secret says
whether it is set, never its value or the path of its file.

Which settings there are and how they are grouped: ``register``. What
applies now and how it changes: ``live``. The changes of the page and
which of them are confirmed: ``changes``, the save of the page:
``saving``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from ...config import Settings
from ...data.models import ProviderType
from ...data.storage import Source
from ...errors import ForbiddenError
from ..auth import AuthService
from ..rights import Access
from .changes import AppChanged, AppTaken, Changes, Changing, Proof
from .kinds import Kind, choices_of, setting_kind
from .live import Applied, Imported, LiveSettings
from .probe import SecretProbe, Tried
from .register import GROUPS, Entry, variable
from .saving import Review, Saving, Typed
from .values import taken

# What a value is, as an answer names it.
# Where a value comes from: the default, the configuration (the
# environment or the settings file, one word for both), or a change made
# while the service runs.
Origin = Literal["default", "outside", "changed"]
# A value as an answer holds it.
Value = int | float | bool | str | list[str] | None


@dataclass(frozen=True, slots=True)
class Shown:
    """One setting as a caller sees it. ``value`` is None for a secret,
    ``set`` says whether it is given. ``changeable``: it can be changed
    now. ``at_start``: it is read at the start alone. ``configured``: the
    value the configuration names when another one applies, None
    otherwise. ``fixed``: for a setting that adds to the configuration,
    the entries the configuration names, which always apply."""

    name: str
    variable: str
    label: str
    help: str
    kind: Kind
    value: Value
    set: bool
    origin: Origin
    minimum: float | None = None
    exclusive_minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None
    changeable: bool = False
    at_start: bool = False
    configured: Value = None
    fixed: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class ShownGroup:
    """A group as a caller sees it: its title, a sentence on what it
    holds, and its settings."""

    name: str
    title: str
    description: str
    settings: tuple[Shown, ...]


@dataclass(frozen=True, slots=True)
class ShownSettings:
    """Where the changeable settings come from, and every group."""

    source: Source
    groups: tuple[ShownGroup, ...]


class SettingsView:
    """The settings the service runs with, as a caller with
    ``get_settings`` sees them, and their changes on the page for one with
    ``change_settings``. The host changes them on ``live`` itself."""

    def __init__(
        self,
        live: LiveSettings,
        auth: AuthService,
        accounts: Callable[[ProviderType], int] | None = None,
        probe: SecretProbe | None = None,
    ) -> None:
        """``accounts``: how many accounts of a provider there are, of
        every user, for what a change of its app asks to connect again.
        ``probe`` tries a new secret of an app before it is written."""
        self._live = live
        self._changes = Changes(live, auth, accounts, probe)
        self._saving = Saving(live, auth, self._changes.offered)

    @property
    def live(self) -> LiveSettings:
        return self._live

    async def tried(self, step: str, changes: dict[str, Any]) -> Tried | None:
        """For the host: whether the provider takes the secret of a change
        of an app, before ``live`` writes it. ``Changes.tried``."""
        return await self._changes.tried(step, changes)

    def shown(self, access: Access) -> ShownSettings:
        """Every group, each with its settings."""
        _allowed(access, "get_settings")
        return applying(self._live)

    def changing(self, access: Access) -> Changing | None:
        """What the page offers ``access`` to change, None for a caller
        who may read the settings and not change them."""
        _allowed(access, "get_settings")
        if not access.allows("change_settings"):
            return None
        return self._changes.changing(access)

    def review(self, access: Access, typed: dict[str, Typed]) -> Review:
        """What saving ``typed`` would change, and what it refuses."""
        _allowed(access, "change_settings")
        return self._saving.review(typed)

    async def save(self, access: Access, typed: dict[str, Typed], proof: Proof) -> int:
        """``typed`` saved with one proof: ``Saving.save``."""
        _allowed(access, "change_settings")
        return await self._saving.save(access, typed, proof)

    async def switch(self, access: Access, name: str, on: bool, proof: Proof) -> None:
        _allowed(access, "change_settings")
        await self._changes.switch(access, name, on, proof)

    async def set_number(
        self, access: Access, name: str, number: str, proof: Proof
    ) -> None:
        _allowed(access, "change_settings")
        await self._changes.set_number(access, name, number, proof)

    async def choose(
        self, access: Access, name: str, choice: str, proof: Proof
    ) -> None:
        _allowed(access, "change_settings")
        await self._changes.choose(access, name, choice, proof)

    async def add(self, access: Access, name: str, entry: str, proof: Proof) -> None:
        _allowed(access, "change_settings")
        await self._changes.add(access, name, entry, proof)

    async def remove(self, access: Access, name: str, entry: str, proof: Proof) -> None:
        _allowed(access, "change_settings")
        await self._changes.remove(access, name, entry, proof)

    async def reset(self, access: Access, name: str, proof: Proof) -> None:
        _allowed(access, "change_settings")
        await self._changes.reset(access, name, proof)

    async def take(self, access: Access, name: str, proof: Proof) -> None:
        _allowed(access, "change_settings")
        await self._changes.take(access, name, proof)

    async def set_app(
        self,
        access: Access,
        step: str,
        client_id: str,
        secret: str,
        tenant: str | None,
        proof: Proof,
    ) -> AppChanged:
        _allowed(access, "change_settings")
        return await self._changes.set_app(
            access, step, client_id, secret, tenant, proof
        )

    async def remove_app(self, access: Access, step: str, proof: Proof) -> None:
        _allowed(access, "change_settings")
        await self._changes.remove_app(access, step, proof)

    async def take_app(self, access: Access, step: str, proof: Proof) -> AppTaken:
        _allowed(access, "change_settings")
        return await self._changes.take_app(access, step, proof)

    async def import_settings(
        self, access: Access, proof: Proof, *, overwrite: bool = False
    ) -> Imported:
        _allowed(access, "change_settings")
        return await self._changes.import_settings(access, proof, overwrite=overwrite)


def _allowed(access: Access, operation: str) -> None:
    """``operation`` for ``access``. A caller that came through a
    connected app is refused: the settings are the administration of the
    service."""
    access.require(operation)
    if access.connection is not None:
        raise ForbiddenError("an app cannot read or change the settings of the service")


def applying(live: LiveSettings) -> ShownSettings:
    """Every group as it applies now, for a caller already allowed to
    read them."""
    applied = live.now()
    return ShownSettings(
        applied.source,
        tuple(
            ShownGroup(
                group.name,
                group.title,
                group.description,
                tuple(
                    _shown(live, applied, entry)
                    for entry in group.entries
                    if entry.shown
                ),
            )
            for group in GROUPS
            if any(entry.shown for entry in group.entries)
        ),
    )


def _shown(live: LiveSettings, applied: Applied, entry: Entry) -> Shown:
    start = live.start
    named = start.model_fields_set
    ruled = (
        entry.changeable
        and applied.source == "database"
        and taken(entry.name, applied.rows)
    )
    if entry.secret_file is not None:
        given = (
            getattr(applied.settings, entry.name) is not None
            or getattr(applied.settings, entry.secret_file) is not None
        )
        outside = entry.name in named or entry.secret_file in named
        return Shown(
            name=entry.name,
            variable=variable(entry.name),
            label=entry.label,
            help=entry.help,
            kind="secret",
            value=None,
            set=given,
            origin=_origin(applied, entry.name, ruled, outside),
            changeable=ruled,
        )
    field = Settings.model_fields[entry.name]
    bounds = _bounds(field.metadata)
    value = _value(getattr(applied.settings, entry.name))
    configured = _value(live.configured(entry.name))
    return Shown(
        name=entry.name,
        variable=variable(entry.name),
        label=entry.label,
        help=entry.help,
        kind=setting_kind(field.annotation),
        value=value,
        set=True,
        origin=_origin(applied, entry.name, ruled, entry.name in named),
        minimum=bounds.get("minimum"),
        exclusive_minimum=bounds.get("exclusive_minimum"),
        maximum=bounds.get("maximum"),
        choices=choices_of(field.annotation),
        changeable=ruled,
        at_start=entry.at_start,
        configured=(
            configured
            if ruled and not entry.adds and entry.name in named and configured != value
            else None
        ),
        fixed=tuple(getattr(start, entry.name)) if entry.adds else None,
    )


def _origin(applied: Applied, name: str, ruled: bool, named: bool) -> Origin:
    if not ruled:
        return "outside" if named else "default"
    row = applied.rows.get(name)
    if row is None or row.origin not in ("outside", "changed"):
        return "default"
    return "outside" if row.origin == "outside" else "changed"


# The bounds of a field as pydantic keeps them, and their names here.
_BOUNDS = (("ge", "minimum"), ("gt", "exclusive_minimum"), ("le", "maximum"))


def _bounds(metadata: list[Any]) -> dict[str, float]:
    found: dict[str, float] = {}
    for item in metadata:
        for attribute, name in _BOUNDS:
            bound = getattr(item, attribute, None)
            if isinstance(bound, int | float):
                found[name] = float(bound)
    return found


def _value(value: object) -> Value:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, list):
        return [str(item) for item in value]
    return str(value)
