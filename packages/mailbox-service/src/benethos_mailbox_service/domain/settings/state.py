"""The newest state of the settings (docs/mailbox-service/concept/settings.md
7.10): those of the start, with the changeable ones from the database
once it is their source, read again when the counter of the store
moved.

A state is whole: one record of everything that applies, with the
counter it was read at. The counter is looked at every few seconds, so a
change from the command line beside a running service applies within
seconds. A store away or a row this version cannot read keeps the last
state: the service never falls back to the defaults or to the
configuration by itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ...config import Settings
from ...data.storage import SettingsRepository, Source, StoredSetting
from ...errors import ConflictError, StorageUnavailableError
from ..activity import SERVICE, ActivityLog
from ..activity import system as told
from .apps import Apps
from .register import ENTRIES
from .values import Seals, applying, checked, is_secret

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


class StoredState:
    """What the settings of ``start`` are with the rows of ``store``."""

    def __init__(
        self,
        start: Settings,
        store: SettingsRepository,
        activity: ActivityLog,
        clock: Callable[[], datetime],
        check: Callable[[Settings], object] | None,
        seals: Seals | None,
    ) -> None:
        self.start = start
        self.store = store
        self.activity = activity
        self.apps = Apps(start, seals, clock)
        self._seals = seals
        self._clock = clock
        self._check = check
        self._follow: Callable[[Settings], None] | None = None
        self._applied: Applied | None = None
        self._counter = 0
        self._looked_at: datetime | None = None

    def follow(self, told: Callable[[Settings], None]) -> None:
        """``told`` each new state from now on."""
        self._follow = told

    def latest(self) -> Applied:
        """The newest state, read again when the counter of the store
        moved, looked at every few seconds. A store away keeps the last
        state."""
        now = self._clock()
        looked = self._looked_at
        applied = self._applied
        if applied is None:
            return self.fresh()
        if looked is None or not looked <= now < looked + EVERY:
            self._looked_at = now
            try:
                if self.store.counter() != self._counter:
                    return self.fresh()
            except StorageUnavailableError:
                return applied
        return applied

    def fresh(self) -> Applied:
        """The newest state, read now whatever the counter says. A row
        this version cannot read keeps the last state and the log names
        it. Without a last state the service cannot start on it."""
        state = self.store.state()
        settings, unread = applying(self.start, state.source, state.rows, self._seals)
        self._counter = state.counter
        self._looked_at = self._clock()
        if unread:
            self.activity.record(told.SettingsUnread(by=SERVICE, settings=unread))
            if self._applied is None:
                raise ConflictError(UNREAD.format(", ".join(unread)))
            return self._applied
        before = self._applied
        self._applied = Applied(settings, state.source, state.rows, state.counter)
        if self._follow is not None and before is not None:
            if before.settings != settings:
                self._follow(settings)
        return self._applied

    def base(self) -> Applied:
        """The newest rows, for a change. One this version cannot read is
        left out, so a change can replace it."""
        state = self.store.state()
        settings, _ = applying(self.start, state.source, state.rows, self._seals)
        return Applied(settings, state.source, state.rows, state.counter)

    def moved(self) -> None:
        """The store was written here: the counter is asked at the next
        look."""
        self._looked_at = None

    def checked(self, settings: Settings, values: dict[str, Any]) -> Settings:
        """``settings`` with ``values``, held to the checks of the start
        and to the one handed in."""
        held = checked(settings, values)
        if self._check is not None:
            self._check(held)
        return held

    def row(self, name: str, value: str | None, origin: str) -> StoredSetting:
        """A row of the store: its value as JSON, None for the default."""
        return StoredSetting(name, value, origin, self._clock())

    def configured(self, name: str) -> Any:
        """The value the configuration names for ``name``, None when it
        names none. For a secret, None as well: it is read only to be
        taken."""
        if is_secret(name) or name not in self.start.model_fields_set:
            return None
        return getattr(self.start, name)

    def named(self, name: str) -> Any:
        """What the configuration names for a setting it rules alone, None
        for one that adds to it."""
        return None if ENTRIES[name].adds else self.configured(name)
