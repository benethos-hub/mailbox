"""The app of each provider among the settings
(docs/mailbox-service/concept/settings.md): its client id, its secret
and, for Microsoft, who may sign in, the settings of one step. They
change together, held to the checks as a whole. A secret is sealed by
the vault into its row of the table of sealed settings, never written
as a value, and recorded as set or not set alone.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import SecretStr

from ...config import Settings
from ...data.models import ProviderType
from ...data.storage import StoredSetting
from ...errors import BadRequestError, ConflictError, NotFoundError
from .register import ENTRIES, SECRET_FILES, STEPS, variable
from .values import (
    IN_STEP,
    UNSEALABLE,
    Read,
    Seals,
    as_json,
    configured_secret,
    held_outside,
    is_secret,
    label,
    line_of,
)

# The settings of a step that change alone: a secret for the same app,
# the tenant. A client id changes with its step.
ALONE = frozenset(
    {*(name for name in IN_STEP if is_secret(name)), "oauth_microsoft_tenant"}
)


# The kind of account that signs in with each app.
PROVIDERS: dict[str, ProviderType] = {
    "microsoft": ProviderType.MICROSOFT,
    "google": ProviderType.GMAIL,
}


def names_of(step: str) -> tuple[str, ...]:
    """The settings of the app ``step``."""
    if step not in STEPS:
        raise NotFoundError(f"there is no app {step}")
    return STEPS[step]


def step_of(name: str) -> str | None:
    """The app the setting ``name`` belongs to, None for one of none."""
    entry = ENTRIES.get(name)
    return entry.step if entry is not None else None


def client_id_of(step: str) -> str:
    """The setting of the client id of the app ``step``."""
    return next(n for n in names_of(step) if n not in ALONE)


def secret_of(step: str) -> str:
    """The setting of the secret of the app ``step``."""
    return next(n for n in names_of(step) if is_secret(n))


def tenant_of(step: str) -> str | None:
    """The setting of who may sign in, for an app that has one."""
    found = [n for n in names_of(step) if n in ALONE and not is_secret(n)]
    return found[0] if found else None


def named_app(start: Settings, names: tuple[str, ...]) -> dict[str, Any] | None:
    """The app the configuration names, its secret read from its file or
    the environment. None when it names no setting of it."""
    named = {*names, *(SECRET_FILES[n] for n in names if is_secret(n))}
    if not named & start.model_fields_set:
        return None
    return {
        name: (
            configured_secret(start, name) if is_secret(name) else getattr(start, name)
        )
        for name in names
    }


def differing(settings: Settings, values: dict[str, Any]) -> list[str]:
    """The settings whose value in ``values`` is not the one that applies,
    a secret by its text."""
    return [
        name
        for name, value in values.items()
        if _text(value) != _text(getattr(settings, name))
    ]


def with_files(values: dict[str, Any]) -> dict[str, Any]:
    """``values`` with the file of each secret none: the database rules
    it."""
    files = {SECRET_FILES[name]: None for name in values if is_secret(name)}
    return {**values, **files}


@dataclass(frozen=True, slots=True)
class ImportedApps:
    """What an import takes of the apps: the ``rows``, the settings of an
    app stored otherwise in ``others``, and in ``outside`` where the
    configuration still holds a secret taken."""

    rows: list[StoredSetting] = field(default_factory=list)
    others: list[str] = field(default_factory=list)
    outside: list[str] = field(default_factory=list)


class Apps:
    """The settings of the apps, as the start names them and as rows hold
    them. ``seals``: the vault, None while the service has no keys."""

    def __init__(
        self, start: Settings, seals: Seals | None, clock: Callable[[], datetime]
    ) -> None:
        self._start = start
        self._seals = seals
        self._clock = clock

    def changed(
        self, names: tuple[str, ...], changes: dict[str, Any], settings: Settings
    ) -> dict[str, Any]:
        """The settings of an app after ``changes`` to those that apply. A
        setting not named stays. A new client id without a secret takes no
        secret of the app before: a secret belongs to its app. A secret
        None or empty is removed."""
        unknown = sorted(set(changes) - set(names))
        if unknown:
            raise BadRequestError(
                f"{unknown[0]} is no setting of the app {step_of(names[0])}"
            )
        current = {name: getattr(settings, name) for name in names}
        values = {**current, **{n: _given(n, v) for n, v in changes.items()}}
        if any(n not in ALONE and values[n] != current[n] for n in names):
            for name in names:
                if is_secret(name) and name not in changes:
                    values[name] = None
        return values

    def configured(self, names: tuple[str, ...]) -> dict[str, Any] | None:
        """The app the configuration names: ``named_app``."""
        return named_app(self._start, names)

    def missing(
        self, rows: dict[str, StoredSetting], settings: Settings
    ) -> tuple[list[StoredSetting], list[str]]:
        """The rows of each app ``rows`` lack, as the configuration names
        it, and where it still holds a secret. An app whose secret cannot
        be sealed yet, before the keys exist, stays without rows: the
        configuration's applies until a start seals it. Of an app stored
        without a setting a later version added, that one alone, at its
        default unless the app is the configuration's."""
        found: list[StoredSetting] = []
        outside: list[str] = []
        for names in STEPS.values():
            lacking = tuple(name for name in names if name not in rows)
            if not lacking:
                continue
            try:
                values = self.configured(names) or {}
                held = {n: values.get(n) for n in names if n not in lacking}
                if held and differing(settings, held):
                    values = {}
                found += self.rows(lacking, values, "outside")
            except (ConflictError, *UNSEALABLE):
                continue
            outside += self.outside(lacking, values)
        return found, outside

    def imported(
        self, rows: dict[str, StoredSetting], stored: Read, overwrite: bool
    ) -> ImportedApps:
        """What an import writes of the apps, over ``rows`` that make
        ``stored``. An app stored otherwise, or in a form that cannot be
        read, is taken only with ``overwrite``."""
        found = ImportedApps()
        for names in STEPS.values():
            present = any(name in rows for name in names)
            unread = [name for name in names if name in stored.unread]
            try:
                values = self.configured(names)
            except ConflictError:
                continue
            if values is None and present and not unread:
                continue
            others = unread
            if values is not None and present and not unread:
                others = differing(stored.settings, values)
            found.others.extend(others)
            if others and not overwrite:
                continue
            try:
                taken = self.rows(names, values or {}, "outside")
            except (ConflictError, *UNSEALABLE):
                # Before the keys exist: as at the start, not taken yet.
                continue
            found.rows.extend(taken)
            found.outside.extend(self.outside(names, values or {}))
        return found

    def named_otherwise(self, settings: Settings) -> list[str]:
        """The settings of the apps the configuration names otherwise than
        ``settings`` hold them."""
        found: list[str] = []
        for names in STEPS.values():
            try:
                named = self.configured(names)
            except ConflictError:
                # A file that cannot be read: the start says it.
                continue
            if named is not None:
                found += differing(settings, named)
        return found

    def file_lines(self, settings: Settings) -> list[str]:
        """The lines a settings file needs to keep the apps of
        ``settings``. A secret is named, never written: it is put into a
        file by hand."""
        lines: list[str] = []
        for names in STEPS.values():
            named = self.configured(names) or {}
            for name in names:
                value = getattr(settings, name)
                if not is_secret(name):
                    if _text(value) != _text(getattr(self._start, name)):
                        lines.append(line_of(settings, name))
                elif _text(value) != _text(named.get(name)):
                    lines.append(
                        f"# {variable(name)}: the secret the database holds, "
                        "put into a file by hand and named there"
                    )
        return lines

    def rows(
        self, names: tuple[str, ...], values: dict[str, Any], origin: str
    ) -> list[StoredSetting]:
        """The rows of an app at ``values``, a setting missing there at its
        default. A secret is sealed into its row, which holds no value."""
        rows = []
        now = self._clock()
        for name in names:
            value = values.get(name)
            if is_secret(name):
                sealed = None
                if value is not None:
                    if self._seals is None:
                        raise ConflictError("the keys of the service are not set up")
                    sealed = self._seals.seal(label(name), value)
                kept = origin if sealed is not None else "default"
                rows.append(StoredSetting(name, None, kept, now, sealed))
            elif value is None or origin == "default":
                rows.append(StoredSetting(name, None, "default", now))
            else:
                rows.append(
                    StoredSetting(name, json.dumps(as_json(value)), origin, now)
                )
        return rows

    def outside(self, names: tuple[str, ...], values: dict[str, Any]) -> list[str]:
        """Where the configuration still holds a secret of ``values``."""
        return [
            where
            for name in names
            if is_secret(name)
            and values.get(name) is not None
            and (where := held_outside(self._start, name)) is not None
        ]


def _given(name: str, value: Any) -> Any:
    """A value of an app as a change gives it: a secret as a secret, an
    empty one none."""
    if not is_secret(name):
        return value
    text = value.get_secret_value() if isinstance(value, SecretStr) else value
    return SecretStr(text) if text else None


def _text(value: Any) -> Any:
    """A value to compare: a secret by its text."""
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    return as_json(value)
