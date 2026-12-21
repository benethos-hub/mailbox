"""The settings that apply now (docs/mailbox-service/concept/settings.md
7.10): those of the start, with the changeable ones from the database
once it is their source.

A state is whole: one record of everything that applies, with the
counter it was read at. A run, a request or a round of a background
loop, takes the newest state when it starts and holds it to its end, so
nothing that runs gets another setting in the middle. A change reaches
the runs that start after it. The newest state is read again when the
counter of the store moved, looked at every few seconds between runs,
so a change from the command line beside a running service applies
within seconds. A store away or a row this version cannot read keeps
the last state: the service never falls back to the defaults or to the
configuration by itself. A change is held to the checks of the start,
with their messages. The settings of one step, the app of a provider,
change together, and a secret among them is sealed by the vault.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from ...common.clock import utc_now
from ...config import Settings
from ...data.storage import SettingsRepository, Source, StoredSetting
from ...errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    StorageUnavailableError,
)
from ..activity import SERVICE, ActivityLog, Actor
from ..activity import system as told
from .apps import ALONE, Apps, names_of, step_of, with_files
from .plan import planned
from .register import CHANGEABLE, ENTRIES, variable
from .values import (
    IN_STEP,
    Seals,
    applying,
    as_json,
    checked,
    default_of,
    is_secret,
    said,
    value_of,
    written,
)

# How long the settings read are taken as they are before the counter of
# the store is asked again.
EVERY = timedelta(seconds=5)

# Why a service cannot start on rows it cannot read.
UNREAD = (
    "the database holds {} in a form this version cannot read: set them "
    "anew with settings set, or back to the default with settings unset"
)


@dataclass(frozen=True, slots=True)
class Applied:
    """One state: the settings, where the changeable ones come from, the
    rows read, and the counter of the store they were read at. Never
    changed, a change makes a new one."""

    settings: Settings
    source: Source
    rows: dict[str, StoredSetting] = field(default_factory=dict)
    counter: int = 0


@dataclass(frozen=True, slots=True)
class Imported:
    """What an import took, and what it took over a stored value.
    ``outside``: where the configuration still holds a secret it took,
    for the operator to remove it there."""

    taken: tuple[str, ...]
    overwritten: tuple[str, ...]
    outside: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Run:
    live: LiveSettings
    applied: Applied


# The state of the run in progress. Each request and each task has its
# own, so runs side by side do not see each other's.
_RUN: ContextVar[_Run | None] = ContextVar("settings_run", default=None)


class LiveSettings:
    """The settings of ``start`` as they apply now, and their changes."""

    def __init__(
        self,
        start: Settings,
        store: SettingsRepository,
        activity: ActivityLog,
        *,
        clock: Callable[[], datetime] = utc_now,
        check: Callable[[Settings], object] | None = None,
        seals: Seals | None = None,
    ) -> None:
        """``check``: a check of a changed state the register cannot make,
        such as the kinds of account it names, which raises to refuse it.
        ``seals``: the vault, which seals and opens a secret."""
        self._start = start
        self._seals = seals
        self._apps = Apps(start, seals, clock)
        self._store = store
        self._activity = activity
        self._clock = clock
        self._check = check
        self._follow: Callable[[Settings], None] | None = None
        self._applied: Applied | None = None
        self._counter = 0
        self._looked_at: datetime | None = None

    def follow(self, told: Callable[[Settings], None]) -> None:
        """``told`` each new state that applies from now on, for what
        applies to the whole process at once, such as the level of the
        log: the one setting no run holds to its start. A change through
        the service tells it at once, one from the command line beside it
        when the service next looks at the store."""
        self._follow = told

    @property
    def start(self) -> Settings:
        """The settings the service started with."""
        return self._start

    def now(self) -> Applied:
        """What applies to the run in progress: the state it took at its
        start. Outside a run, the newest state."""
        run = _RUN.get()
        if run is not None and run.live is self:
            return run.applied
        return self.latest()

    def latest(self) -> Applied:
        """The newest state, read again when the counter of the store
        moved, looked at every few seconds. A store away keeps the last
        state."""
        now = self._clock()
        looked = self._looked_at
        applied = self._applied
        if applied is None:
            return self._fresh()
        if looked is None or not looked <= now < looked + EVERY:
            self._looked_at = now
            try:
                if self._store.counter() != self._counter:
                    return self._fresh()
            except StorageUnavailableError:
                return applied
        return applied

    @contextmanager
    def run(self) -> Iterator[Applied]:
        """A run: every read within it answers from one state, the newest
        when it starts."""
        applied = self.latest()
        token = _RUN.set(_Run(self, applied))
        try:
            yield applied
        finally:
            _RUN.reset(token)

    def current(self) -> Settings:
        return self.now().settings

    def newest(self) -> Settings:
        """The settings the newest rows hold, the base of a change."""
        return self._base().settings

    def import_others(self) -> tuple[str, ...]:
        """The settings an import would take over another stored value."""
        applied = self._base()
        others = [
            name
            for name in sorted(CHANGEABLE - IN_STEP)
            if (row := applied.rows.get(name)) is not None
            and (named := self._named(name)) is not None
            and as_json(value_of(row)) != as_json(named)
        ]
        others += self._apps.named_otherwise(applied.settings, applied.rows)
        return tuple(sorted(others))

    def _named(self, name: str) -> Any:
        """What the configuration names for a setting it rules alone, None
        for one that adds to it."""
        return None if ENTRIES[name].adds else self.configured(name)

    def configured(self, name: str) -> Any:
        """The value the configuration names for ``name``, None when it
        names none. For a secret, None as well: it is read only to be
        taken."""
        if is_secret(name) or name not in self._start.model_fields_set:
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
            for name in sorted(CHANGEABLE - IN_STEP)
            if name not in applied.rows
        ]
        missing, outside = self._apps.missing(applied.rows)
        rows += missing
        if rows:
            taken = tuple(row.name for row in rows if row.origin == "outside")
            self._store.write(rows)
            if taken:
                self._activity.record(
                    told.SettingsTaken(by=SERVICE, taken=taken, outside=tuple(outside))
                )
            applied = self._fresh()
        named_otherwise = [
            name
            for name in sorted(CHANGEABLE - IN_STEP)
            if (named := self._named(name)) is not None
            and as_json(named) != as_json(getattr(applied.settings, name))
        ]
        named_otherwise += self._apps.named_otherwise(applied.settings)
        for name in sorted(named_otherwise):
            self._activity.record(told.SettingNamedOtherwise(by=SERVICE, setting=name))

    def set(self, name: str, value: Any, by: Actor) -> None:
        """``name`` set to ``value``, a ``save`` of one. Of a step, what is
        whole by itself changes alone: a secret for the same app, a tenant."""
        if name in IN_STEP:
            if name not in ALONE:
                raise BadRequestError(
                    f"{name} changes with the app of its provider: "
                    f"set the app {ENTRIES[name].step} as a whole"
                )
            self.set_app(step_of(name), {name: value}, by)
            return
        self.save({name: value}, (), by)

    def save(self, values: dict[str, Any], resets: Collection[str], by: Actor) -> None:
        """Settings in one step, checked as a whole (``plan``): ``values``
        set, ``resets`` back to the default, a record each with its how."""
        applied, _, rows = self.planned(values, resets)
        hows = {name: "set" for name in values} | {name: "reset" for name in resets}
        self._write(applied, rows, hows, by)

    def planned(
        self, values: dict[str, Any], resets: Collection[str]
    ) -> tuple[Applied, Settings, list[StoredSetting]]:
        """What ``save`` would write, checked, nothing written: the state
        it starts from, the settings it makes and its rows."""
        applied = self._changeable(*values, *resets)
        check = partial(self._checked, applied.settings)
        held, rows = planned(self._start, values, resets, check, self._row)
        return applied, held, rows

    def set_app(self, step: str, changes: dict[str, Any], by: Actor) -> None:
        """The app of a provider, the settings of ``step``, changed in one
        step and held to the checks as a whole. A setting not named stays.
        The rules of a change: ``Apps.changed``."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values, changed = self._apps.changed(names, changes, applied.settings)
        self._checked(applied.settings, with_files(values))
        rows = self._apps.rows(names, values, "changed")
        self._write(applied, rows, "set", by, changed)

    def app_after(self, step: str, changes: dict[str, Any]) -> Settings:
        """The settings ``set_app`` would make, checked, nothing written."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values, _ = self._apps.changed(names, changes, applied.settings)
        return self._checked(applied.settings, with_files(values))

    def reset_app(self, step: str, by: Actor) -> None:
        """The app of a provider removed: each setting of ``step`` back to
        its default."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values = {name: default_of(name) for name in names}
        self._checked(applied.settings, with_files(values))
        self._write(applied, self._apps.rows(names, values, "default"), "reset", by)

    def take_app(self, step: str, by: Actor) -> tuple[str, ...]:
        """The app of a provider as the configuration names it, its secret
        read from its file or the environment and sealed. Answers where
        the configuration still holds the secret: removing it there is the
        operator's."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values = self._apps.configured(names)
        if values is None:
            raise ConflictError(f"the configuration names no app {step}")
        self._checked(applied.settings, with_files(values))
        self._write(applied, self._apps.rows(names, values, "outside"), "taken", by)
        return tuple(self._apps.outside(names, values))

    def reset(self, name: str, by: Actor) -> None:
        """``name`` back to its default. A default a later version
        changes arrives. A client id goes back with its whole app."""
        if name in IN_STEP:
            if name in ALONE:
                self.set_app(step_of(name), {name: default_of(name)}, by)
            else:
                self.reset_app(step_of(name), by)
            return
        self.save({}, (name,), by)

    def take(self, name: str, by: Actor) -> tuple[str, ...]:
        """``name`` set to the value the configuration names, a setting of
        a step with its whole app. Answers where the configuration still
        holds a secret taken."""
        if name in IN_STEP:
            return self.take_app(step_of(name), by)
        applied = self._changeable(name)
        if ENTRIES[name].adds:
            raise ConflictError(
                f"{name} always holds the entries the configuration names"
            )
        named = self.configured(name)
        if named is None:
            raise ConflictError(f"the configuration names no value for {name}")
        self._checked(applied.settings, {name: named})
        row = self._row(name, json.dumps(as_json(named)), "outside")
        self._write(applied, [row], "taken", by)
        return ()

    def import_settings(self, by: Actor, *, overwrite: bool = False) -> Imported:
        """The database made the source, with each changeable setting the
        configuration names. A stored value the configuration names
        otherwise is named and nothing changes, unless ``overwrite``."""
        applied = self._base()
        rows: list[StoredSetting] = []
        others: list[str] = []
        for name in sorted(CHANGEABLE - IN_STEP):
            row = applied.rows.get(name)
            named = self._named(name)
            if named is None:
                if row is None:
                    rows.append(self._row(name, None, "default"))
                continue
            if row is not None and as_json(value_of(row)) != as_json(named):
                others.append(name)
                if not overwrite:
                    continue
            rows.append(self._row(name, json.dumps(as_json(named)), "outside"))
        taken, others_too, outside = self._apps.imported(
            applied.rows, applied.settings, overwrite
        )
        rows += taken
        others = sorted([*others, *others_too])
        if others and not overwrite:
            raise ConflictError(
                "the database holds other values for "
                f"{', '.join(others)}: import with the word to overwrite them"
            )
        done = Imported(
            tuple(row.name for row in rows if row.origin == "outside"),
            tuple(others),
            tuple(outside),
        )
        with self._activity.atomic():
            self._store.write(rows, source="database")
            self._activity.record(
                told.SettingsImported(
                    by=by, taken=done.taken, overwritten=done.overwritten
                )
            )
        self._looked_at = None
        return done

    def use_file(self, by: Actor) -> list[str]:
        """The configuration made the source again. The rows stay. Answers
        the line a settings file needs for each setting whose value would
        change by it."""
        applied = self._base()
        if applied.source != "database":
            raise ConflictError("the settings come from the configuration already")
        lines = [
            f"{variable(name)}={written(getattr(applied.settings, name))}"
            for name in sorted(CHANGEABLE - IN_STEP)
            if as_json(getattr(applied.settings, name))
            != as_json(getattr(self._start, name))
        ]
        lines += self._apps.file_lines(applied.settings)
        with self._activity.atomic():
            self._store.write([], source="configuration")
            self._activity.record(told.SettingsSourceChanged(by=by))
        self._looked_at = None
        return lines

    def _changeable(self, *names: str) -> Applied:
        for name in names:
            if name not in ENTRIES:
                raise NotFoundError(f"there is no setting {name}")
            if name not in CHANGEABLE:
                raise ConflictError(f"{name} is read from the configuration")
        applied = self._base()
        if applied.source != "database":
            raise ConflictError(
                "the settings come from the configuration: import them first"
            )
        return applied

    def _write(
        self,
        applied: Applied,
        rows: list[StoredSetting],
        how: str | dict[str, str],
        by: Actor,
        recorded: list[str] | None = None,
    ) -> None:
        """``rows`` written in one step, and a record of each setting in
        ``recorded``, every one written when None, with ``how`` it changed,
        one for all or by setting. A secret is recorded as set or not
        set."""
        names = [row.name for row in rows] if recorded is None else recorded
        before = {name: said(applied.settings, name) for name in names}
        with self._activity.atomic():
            self._store.write(rows)
            now = self._base().settings
            for name in names:
                self._activity.record(
                    told.SettingChanged(
                        by=by,
                        setting=name,
                        how=how if isinstance(how, str) else how[name],
                        before=before[name],
                        after=said(now, name),
                    )
                )
        self._looked_at = None
        # What applies to the whole process follows at once.
        self.latest()

    def _from_configuration(self, name: str) -> StoredSetting:
        named = self._named(name)
        if named is None:
            return self._row(name, None, "default")
        return self._row(name, json.dumps(as_json(named)), "outside")

    def _row(self, name: str, value: str | None, origin: str) -> StoredSetting:
        return StoredSetting(name, value, origin, self._clock())

    def _checked(self, settings: Settings, values: dict[str, Any]) -> Settings:
        """``settings`` with ``values``, held to the checks of the start
        and to the one handed in."""
        held = checked(settings, values)
        if self._check is not None:
            self._check(held)
        return held

    def _fresh(self) -> Applied:
        """The newest state, read now whatever the counter says. A row
        this version cannot read keeps the last state and the log names
        it. Without a last state the service cannot start on it."""
        state = self._store.state()
        settings, unread = applying(self._start, state.source, state.rows, self._seals)
        self._counter = state.counter
        self._looked_at = self._clock()
        if unread:
            self._activity.record(told.SettingsUnread(by=SERVICE, settings=unread))
            if self._applied is None:
                raise ConflictError(UNREAD.format(", ".join(unread)))
            return self._applied
        before = self._applied
        self._applied = Applied(settings, state.source, state.rows, state.counter)
        if self._follow is not None and before is not None:
            if before.settings != settings:
                self._follow(settings)
        return self._applied

    def _base(self) -> Applied:
        """The newest rows, for a change. One this version cannot read is
        left out, so a change can replace it."""
        state = self._store.state()
        settings, _ = applying(self._start, state.source, state.rows, self._seals)
        return Applied(settings, state.source, state.rows, state.counter)
