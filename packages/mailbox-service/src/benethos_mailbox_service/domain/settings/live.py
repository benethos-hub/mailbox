"""The settings that apply now (docs/mailbox-service/concept/settings.md
7.10), and their changes.

A run, a request or a round of a background loop, takes the newest state
when it starts and holds it to its end, so nothing that runs gets
another setting in the middle. A change reaches the runs that start
after it. It is held to the checks of the start, with their messages.
The settings of one step, the app of a provider, change together, and a
secret among them is sealed by the vault.

How the state is read: ``state``. Where the settings come from and how
that changes: ``source``.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

from ...common.clock import utc_now
from ...config import Settings
from ...data.storage import SettingsRepository, StoredSetting
from ...errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    StorageUnavailableError,
)
from ..activity import ActivityLog, Actor
from ..activity import system as told
from .apps import ALONE, differing, names_of, step_of, with_files
from .plan import planned
from .register import CHANGEABLE, ENTRIES
from .source import Imported, SettingsSource, UsedFile
from .state import Applied, StoredState, unread_said
from .values import Seals, checked, default_of, said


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
        seals: Seals | None = None,
        lenient: bool = False,
    ) -> None:
        """``seals``: the vault, which seals and opens a secret.
        ``lenient``: rows this version cannot read are left out instead of
        refused, for a command: ``StoredState``."""
        self._state = StoredState(start, store, activity, clock, seals, lenient)
        self._source = SettingsSource(self._state)

    def follow(self, told: Callable[[Settings], None]) -> None:
        """``told`` each new state that applies from now on, for what
        applies to the whole process at once, such as the level of the
        log: the one setting no run holds to its start. A change through
        the service tells it at once, one from the command line beside it
        when the service next looks at the store."""
        self._state.follow(told)

    @property
    def start(self) -> Settings:
        """The settings the service started with."""
        return self._state.start

    def now(self) -> Applied:
        """What applies to the run in progress: the state it took at its
        start. Outside a run, the newest state."""
        run = _RUN.get()
        if run is not None and run.live is self:
            return run.applied
        return self.latest()

    def latest(self) -> Applied:
        """The newest state: ``StoredState.latest``."""
        return self._state.latest()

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

    def days(self, name: str) -> int:
        """The days ``name`` says records are kept. 0, every record, while
        its row cannot be read: the value that stands in for it never
        decides what is removed for good."""
        applied = self.now()
        kept: int = getattr(applied.settings, name)
        return 0 if name in applied.unread else kept

    def newest(self) -> Settings:
        """The settings the newest rows hold, the base of a change."""
        return self._state.base().settings

    def configured(self, name: str) -> Any:
        """The value the configuration names: ``StoredState.configured``."""
        return self._state.configured(name)

    def take_once(self) -> None:
        """At the start of a service: ``SettingsSource.take_once``."""
        self._source.take_once()

    def import_others(self) -> tuple[str, ...]:
        """The settings an import would take over another stored value."""
        return self._source.import_others()

    def import_settings(self, by: Actor, *, overwrite: bool = False) -> Imported:
        """The database made the source: ``SettingsSource``."""
        return self._source.import_settings(by, overwrite=overwrite)

    def use_file(self, by: Actor) -> UsedFile:
        """The configuration made the source again: ``SettingsSource``."""
        return self._source.use_file(by)

    def set(self, name: str, value: Any, by: Actor) -> None:
        """``name`` set to ``value``, a ``save`` of one. Of a step, what is
        whole by itself changes alone: a secret for the same app, a tenant."""
        step = step_of(name)
        if step is None:
            self.save({name: value}, (), by)
        elif name in ALONE:
            self.set_app(step, {name: value}, by)
        else:
            raise BadRequestError(
                f"{name} changes with the app of its provider: "
                f"set the app {step} as a whole"
            )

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
        check = partial(checked, applied.settings)
        held, rows = planned(self._state.start, values, resets, check, self._state.row)
        return applied, held, rows

    def set_app(self, step: str, changes: dict[str, Any], by: Actor) -> None:
        """The app of a provider, the settings of ``step``, changed in one
        step and held to the checks as a whole. A setting not named stays.
        The rules of a change: ``Apps.changed``."""
        make = partial(self._changed, step, changes)
        applied, values, _ = self._app(step, make, changes)
        moved = differing(applied.settings, values)
        recorded = [name for name in values if name in changes or name in moved]
        rows = self._state.apps.rows(names_of(step), values, "changed")
        self._write(applied, rows, "set", by, recorded)

    def app_after(self, step: str, changes: dict[str, Any]) -> Settings:
        """The settings ``set_app`` would make, checked, nothing written."""
        return self._app(step, partial(self._changed, step, changes), changes)[2]

    def reset_app(self, step: str, by: Actor) -> None:
        """The app of a provider removed: each setting of ``step`` back to
        its default."""
        names = names_of(step)
        applied, values, _ = self._app(
            step, lambda settings: {name: default_of(name) for name in names}, names
        )
        rows = self._state.apps.rows(names, values, "default")
        self._write(applied, rows, "reset", by)

    def take_app(self, step: str, by: Actor) -> tuple[str, ...]:
        """The app of a provider as the configuration names it, its secret
        read from its file or the environment and sealed. Answers where
        the configuration still holds the secret: removing it there is the
        operator's."""
        names = names_of(step)

        def configured(settings: Settings) -> dict[str, Any]:
            values = self._state.apps.configured(names)
            if values is None:
                raise ConflictError(f"the configuration names no app {step}")
            return values

        applied, values, _ = self._app(step, configured, names)
        rows = self._state.apps.rows(names, values, "outside")
        self._write(applied, rows, "taken", by)
        return tuple(self._state.apps.outside(names, values))

    def _changed(
        self, step: str, changes: dict[str, Any], settings: Settings
    ) -> dict[str, Any]:
        return self._state.apps.changed(names_of(step), changes, settings)

    def _app(
        self,
        step: str,
        make: Callable[[Settings], dict[str, Any]],
        given: Collection[str],
    ) -> tuple[Applied, dict[str, Any], Settings]:
        """The one way to a changed app: the state it starts from, the
        settings of ``step`` as ``make`` sets them, and what comes out,
        held to the checks. Nothing is written. Of an app that cannot be
        read, ``given`` names every setting: one that is not would be
        written over with the value that stands in for it."""
        names = names_of(step)
        applied = self._changeable(names[0])
        if set(names) & set(applied.unread) and set(names) - set(given):
            raise BadRequestError(unread_said(names))
        values = make(applied.settings)
        return applied, values, checked(applied.settings, with_files(values))

    def reset(self, name: str, by: Actor) -> None:
        """``name`` back to its default. A default a later version
        changes arrives. A client id goes back with its whole app."""
        step = step_of(name)
        if step is None:
            self.save({}, (name,), by)
        elif name in ALONE:
            self.set_app(step, {name: default_of(name)}, by)
        else:
            self.reset_app(step, by)

    def take(self, name: str, by: Actor) -> tuple[str, ...]:
        """``name`` set to the value the configuration names, a setting of
        a step with its whole app. Answers where the configuration still
        holds a secret taken."""
        step = step_of(name)
        if step is not None:
            return self.take_app(step, by)
        applied = self._changeable(name)
        if ENTRIES[name].adds:
            raise ConflictError(
                f"{name} always holds the entries the configuration names"
            )
        named = self.configured(name)
        if named is None:
            raise ConflictError(f"the configuration names no value for {name}")
        checked(applied.settings, {name: named})
        self._write(applied, [self._state.from_configuration(name)], "taken", by)
        return ()

    def _changeable(self, *names: str) -> Applied:
        for name in names:
            if name not in ENTRIES:
                raise NotFoundError(f"there is no setting {name}")
            if name not in CHANGEABLE:
                raise ConflictError(f"{name} is read from the configuration")
        applied = self._state.base()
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
        set. Refused where the settings changed since ``applied`` was read:
        they were held to the checks with those."""
        names = [row.name for row in rows] if recorded is None else recorded
        before = {name: said(applied.settings, name) for name in names}
        with self._state.activity.atomic():
            self._state.store.write(rows, at=applied.counter)
            now = self._state.base().settings
            for name in names:
                self._state.activity.record(
                    told.SettingChanged(
                        by=by,
                        setting=name,
                        how=how if isinstance(how, str) else how[name],
                        before=before[name],
                        after=said(now, name),
                    )
                )
        self._state.moved()
        # What applies to the whole process follows at once. The change is
        # written: what the look at it meets is no failure of the change,
        # and the next look meets it again.
        with suppress(ConflictError, StorageUnavailableError):
            self.latest()
