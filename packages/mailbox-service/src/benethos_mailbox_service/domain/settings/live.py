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

import json
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

from ...common.clock import utc_now
from ...config import Settings
from ...data.storage import SettingsRepository, StoredSetting
from ...errors import BadRequestError, ConflictError, NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import system as told
from .apps import ALONE, names_of, step_of, with_files
from .plan import planned
from .register import CHANGEABLE, ENTRIES
from .source import Imported, SettingsSource
from .state import Applied, StoredState
from .values import IN_STEP, Seals, as_json, default_of, said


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
        self._state = StoredState(start, store, activity, clock, check, seals)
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

    def use_file(self, by: Actor) -> list[str]:
        """The configuration made the source again: ``SettingsSource``."""
        return self._source.use_file(by)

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
        check = partial(self._state.checked, applied.settings)
        held, rows = planned(self._state.start, values, resets, check, self._state.row)
        return applied, held, rows

    def set_app(self, step: str, changes: dict[str, Any], by: Actor) -> None:
        """The app of a provider, the settings of ``step``, changed in one
        step and held to the checks as a whole. A setting not named stays.
        The rules of a change: ``Apps.changed``."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values, changed = self._state.apps.changed(names, changes, applied.settings)
        self._state.checked(applied.settings, with_files(values))
        rows = self._state.apps.rows(names, values, "changed")
        self._write(applied, rows, "set", by, changed)

    def app_after(self, step: str, changes: dict[str, Any]) -> Settings:
        """The settings ``set_app`` would make, checked, nothing written."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values, _ = self._state.apps.changed(names, changes, applied.settings)
        return self._state.checked(applied.settings, with_files(values))

    def reset_app(self, step: str, by: Actor) -> None:
        """The app of a provider removed: each setting of ``step`` back to
        its default."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values = {name: default_of(name) for name in names}
        self._state.checked(applied.settings, with_files(values))
        self._write(
            applied, self._state.apps.rows(names, values, "default"), "reset", by
        )

    def take_app(self, step: str, by: Actor) -> tuple[str, ...]:
        """The app of a provider as the configuration names it, its secret
        read from its file or the environment and sealed. Answers where
        the configuration still holds the secret: removing it there is the
        operator's."""
        names = names_of(step)
        applied = self._changeable(names[0])
        values = self._state.apps.configured(names)
        if values is None:
            raise ConflictError(f"the configuration names no app {step}")
        self._state.checked(applied.settings, with_files(values))
        self._write(
            applied, self._state.apps.rows(names, values, "outside"), "taken", by
        )
        return tuple(self._state.apps.outside(names, values))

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
        self._state.checked(applied.settings, {name: named})
        row = self._state.row(name, json.dumps(as_json(named)), "outside")
        self._write(applied, [row], "taken", by)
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
        set."""
        names = [row.name for row in rows] if recorded is None else recorded
        before = {name: said(applied.settings, name) for name in names}
        with self._state.activity.atomic():
            self._state.store.write(rows)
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
        # What applies to the whole process follows at once.
        self.latest()
