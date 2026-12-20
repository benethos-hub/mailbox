"""The settings that apply now (docs/mailbox-service/concept/settings.md
7.10): those of the start, with the changeable ones from the database
once it is their source.

Read again when the counter of the store moved, looked at every few
seconds and after every change made here, so a change from the command
line beside a running service applies within seconds. A change is held
to the checks of the start, with their messages.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError

from benethos_mailbox_common.settings import files

from ...common.clock import utc_now
from ...config import Settings
from ...data.storage import SettingsRepository, Source, StoredSetting
from ...errors import BadRequestError, ConflictError, NotFoundError
from ..activity import SERVICE, ActivityLog, Actor
from ..activity import system as said
from .register import CHANGEABLE, GROUPS, Entry, variable

# How long the settings read are taken as they are before the counter of
# the store is asked again.
EVERY = timedelta(seconds=5)

# Every entry by its name.
_ENTRIES: dict[str, Entry] = {
    entry.name: entry for group in GROUPS for entry in group.entries
}


@dataclass(frozen=True, slots=True)
class Applied:
    """What applies now: the settings, where the changeable ones come
    from, and the rows read."""

    settings: Settings
    source: Source
    rows: dict[str, StoredSetting] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Imported:
    """What an import took, and what it took over a stored value."""

    taken: tuple[str, ...]
    overwritten: tuple[str, ...]


class LiveSettings:
    """The settings of ``start`` as they apply now, and their changes."""

    def __init__(
        self,
        start: Settings,
        store: SettingsRepository,
        activity: ActivityLog,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._start = start
        self._store = store
        self._activity = activity
        self._clock = clock
        self._applied: Applied | None = None
        self._counter = 0
        self._looked_at: datetime | None = None

    @property
    def start(self) -> Settings:
        """The settings the service started with."""
        return self._start

    def now(self) -> Applied:
        """What applies now, read again when the store changed."""
        now = self._clock()
        looked = self._looked_at
        applied = self._applied
        if applied is None:
            return self._fresh()
        if looked is None or not looked <= now < looked + EVERY:
            self._looked_at = now
            if self._store.counter() != self._counter:
                return self._fresh()
        return applied

    def current(self) -> Settings:
        return self.now().settings

    def configured(self, name: str) -> Any:
        """The value the configuration names for ``name``, None when it
        names none."""
        if name not in self._start.model_fields_set:
            return None
        return getattr(self._start, name)

    def take_once(self) -> None:
        """At the start of a service: a row for each changeable setting
        that has none, with the value the configuration names or the
        default. Then one line for each the configuration names with
        another value than the one that applies."""
        applied = self._fresh()
        if applied.source != "database":
            return
        rows = [
            self._from_configuration(name)
            for name in sorted(CHANGEABLE)
            if name not in applied.rows
        ]
        if rows:
            taken = tuple(row.name for row in rows if row.origin == "outside")
            self._store.write(rows)
            if taken:
                self._activity.record(said.SettingsTaken(by=SERVICE, taken=taken))
            applied = self._fresh()
        for name in sorted(CHANGEABLE):
            named = None if _ENTRIES[name].adds else self.configured(name)
            if named is None:
                continue
            if _as_json(named) != _as_json(getattr(applied.settings, name)):
                self._activity.record(
                    said.SettingNamedOtherwise(by=SERVICE, setting=name)
                )

    def set(self, name: str, value: Any, by: Actor) -> None:
        """``name`` set to ``value``, held to the checks of the start. For
        a setting that adds to the configuration, ``value`` is the entries
        added."""
        applied = self._changeable(name)
        if _ENTRIES[name].adds:
            fixed = list(getattr(self._start, name))
            added = _entries(value)
            named = [entry for entry in added if entry in fixed]
            if named:
                raise BadRequestError(
                    f"{name}: the configuration names {named[0]} already"
                )
            _checked(applied.settings, name, fixed + added)
            stored = list(dict.fromkeys(added))
            self._write(applied, name, json.dumps(stored), "changed", "set", by)
            return
        checked = _checked(applied.settings, name, value)
        written = json.dumps(_as_json(getattr(checked, name)))
        self._write(applied, name, written, "changed", "set", by)

    def reset(self, name: str, by: Actor) -> None:
        """``name`` back to its default. A default a later version
        changes arrives."""
        applied = self._changeable(name)
        if not _ENTRIES[name].adds:
            _checked(applied.settings, name, _default(name))
        self._write(applied, name, None, "default", "reset", by)

    def take(self, name: str, by: Actor) -> None:
        """``name`` set to the value the configuration names."""
        applied = self._changeable(name)
        if _ENTRIES[name].adds:
            raise ConflictError(
                f"{name} always holds the entries the configuration names"
            )
        named = self.configured(name)
        if named is None:
            raise ConflictError(f"the configuration names no value for {name}")
        _checked(applied.settings, name, named)
        self._write(applied, name, json.dumps(_as_json(named)), "outside", "taken", by)

    def import_settings(self, by: Actor, *, overwrite: bool = False) -> Imported:
        """The database made the source, with each changeable setting the
        configuration names. A stored value the configuration names
        otherwise is named and nothing changes, unless ``overwrite``."""
        applied = self._fresh()
        rows: list[StoredSetting] = []
        others: list[str] = []
        for name in sorted(CHANGEABLE):
            row = applied.rows.get(name)
            named = None if _ENTRIES[name].adds else self.configured(name)
            if named is None:
                if row is None:
                    rows.append(self._row(name, None, "default"))
                continue
            if row is not None and _as_json(_value_of(row)) != _as_json(named):
                others.append(name)
                if not overwrite:
                    continue
            rows.append(self._row(name, json.dumps(_as_json(named)), "outside"))
        if others and not overwrite:
            raise ConflictError(
                "the database holds other values for "
                f"{', '.join(others)}: import with the word to overwrite them"
            )
        done = Imported(
            tuple(row.name for row in rows if row.origin == "outside"),
            tuple(others),
        )
        with self._activity.atomic():
            self._store.write(rows, source="database")
            self._activity.record(
                said.SettingsImported(
                    by=by, taken=done.taken, overwritten=done.overwritten
                )
            )
        self._fresh()
        return done

    def use_file(self, by: Actor) -> list[str]:
        """The configuration made the source again. The rows stay. Answers
        the line a settings file needs for each setting whose value would
        change by it."""
        applied = self._fresh()
        if applied.source != "database":
            raise ConflictError("the settings come from the configuration already")
        lines = [
            f"{variable(name)}={_written(getattr(applied.settings, name))}"
            for name in sorted(CHANGEABLE)
            if _as_json(getattr(applied.settings, name))
            != _as_json(getattr(self._start, name))
        ]
        with self._activity.atomic():
            self._store.write([], source="configuration")
            self._activity.record(said.SettingsSourceChanged(by=by))
        self._fresh()
        return lines

    def _changeable(self, name: str) -> Applied:
        if name not in _ENTRIES:
            raise NotFoundError(f"there is no setting {name}")
        if name not in CHANGEABLE:
            raise ConflictError(f"{name} is read from the configuration")
        applied = self._fresh()
        if applied.source != "database":
            raise ConflictError(
                "the settings come from the configuration: import them first"
            )
        return applied

    def _write(
        self,
        applied: Applied,
        name: str,
        value: str | None,
        origin: str,
        how: str,
        by: Actor,
    ) -> None:
        before = _written(getattr(applied.settings, name))
        with self._activity.atomic():
            self._store.write([self._row(name, value, origin)])
            after = _written(getattr(self._fresh().settings, name))
            self._activity.record(
                said.SettingChanged(
                    by=by, setting=name, how=how, before=before, after=after
                )
            )

    def _from_configuration(self, name: str) -> StoredSetting:
        named = None if _ENTRIES[name].adds else self.configured(name)
        if named is None:
            return self._row(name, None, "default")
        return self._row(name, json.dumps(_as_json(named)), "outside")

    def _row(self, name: str, value: str | None, origin: str) -> StoredSetting:
        return StoredSetting(name, value, origin, self._clock())

    def _fresh(self) -> Applied:
        """Read now, whatever the counter says."""
        state = self._store.state()
        self._counter = state.counter
        self._looked_at = self._clock()
        self._applied = Applied(
            _applying(self._start, state.source, state.rows), state.source, state.rows
        )
        return self._applied


def _applying(
    start: Settings, source: Source, rows: dict[str, StoredSetting]
) -> Settings:
    """The settings of ``start`` with the changeable ones as ``rows`` hold
    them, when the database is their source."""
    if source != "database":
        return start
    update: dict[str, Any] = {}
    for name in CHANGEABLE:
        row = rows.get(name)
        if _ENTRIES[name].adds:
            stored = _value_of(row) if row is not None and row.value else []
            update[name] = list(dict.fromkeys([*getattr(start, name), *stored]))
        else:
            update[name] = _value_of(row) if row is not None else _default(name)
    return start.model_copy(update=update)


def _value_of(row: StoredSetting) -> Any:
    return _default(row.name) if row.value is None else json.loads(row.value)


def _default(name: str) -> Any:
    return Settings.model_fields[name].get_default(call_default_factory=True)


def _checked(settings: Settings, name: str, value: Any) -> Settings:
    """``settings`` with ``name`` at ``value``, held to every check of the
    start. A refusal names the setting and its rule, as the start does."""
    try:
        return Settings.model_validate({**settings.model_dump(), name: value})
    except ValidationError as exc:
        problems = "; ".join(files.problems(Settings, exc))
        raise BadRequestError(f"wrong settings: {problems}") from None


def _entries(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise BadRequestError("a list of entries is a list of texts")
    return list(value)


def _as_json(value: Any) -> Any:
    """A value as JSON holds it."""
    if isinstance(value, Iterable) and not isinstance(value, str):
        return [str(item) for item in value]
    return value


def _written(value: Any) -> str:
    """A value as a line of a settings file writes it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, Iterable) and not isinstance(value, str):
        return json.dumps(_as_json(value))
    return str(value)
