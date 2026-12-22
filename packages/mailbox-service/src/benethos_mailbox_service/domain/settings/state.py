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

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ...config import Settings
from ...data.storage import SettingsRepository, Source, StoredSetting
from ...errors import BadRequestError, ConflictError, StorageUnavailableError
from ..activity import SERVICE, ActivityLog
from ..activity import system as told
from .apps import Apps, step_of
from .register import ENTRIES
from .values import Read, Seals, applying, as_json, is_secret

# How long the settings read are taken as they are before the counter of
# the store is asked again.
EVERY = timedelta(seconds=5)


@dataclass(frozen=True, slots=True)
class Applied:
    """One state: the settings, where the changeable ones come from, the
    rows read, and the counter of the store they were read at. Never
    changed, a change makes a new one. ``unread``: the rows this version
    cannot read, left out."""

    settings: Settings
    source: Source
    rows: dict[str, StoredSetting] = field(default_factory=dict)
    counter: int = 0
    unread: tuple[str, ...] = ()


def unread_said(names: Iterable[str]) -> str:
    """That the rows ``names`` cannot be read, and the way out: a setting
    is mended alone, the app of a provider as a whole."""
    named = tuple(names)
    ways = []
    if any(step_of(name) is None for name in named):
        ways.append(
            "set them anew with settings set, or back to the default "
            "with settings unset"
        )
    for step in dict.fromkeys(filter(None, map(step_of, named))):
        ways.append(
            f"name every setting of the app {step} in one change with settings "
            f"app {step}, or remove it with settings app {step} --remove"
        )
    held = ", ".join(named)
    return (
        f"the database holds {held} in a form this version cannot read: "
        f"{', and '.join(ways)}"
    )


class StoredState:
    """What the settings of ``start`` are with the rows of ``store``."""

    def __init__(
        self,
        start: Settings,
        store: SettingsRepository,
        activity: ActivityLog,
        clock: Callable[[], datetime],
        seals: Seals | None,
        lenient: bool,
    ) -> None:
        """``lenient``: a row this version cannot read is left out, so the
        value of the configuration or the default applies for it. For a
        command, which must be able to mend the row. A service does not
        start on one."""
        self.start = start
        self.store = store
        self.activity = activity
        self.apps = Apps(start, seals, clock)
        self._seals = seals
        self._clock = clock
        self._lenient = lenient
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
        it. Without a last state the service cannot start on it, and a
        command goes on without the row."""
        newest = self.base()
        before = self._applied
        self._counter = newest.counter
        self._looked_at = self._clock()
        if newest.unread:
            names = newest.unread
            self.activity.record(told.SettingsUnread(by=SERVICE, settings=names))
            if not self._lenient:
                if before is None:
                    raise ConflictError(unread_said(names))
                return before
        self._applied = newest
        if self._follow is not None and before is not None:
            if before.settings != newest.settings:
                self._follow(newest.settings)
        return newest

    def base(self) -> Applied:
        """The newest rows, for a change. One this version cannot read is
        left out, so a change can replace it."""
        state = self.store.state()
        read = applying(self.start, state.source, state.rows, self._seals)
        return Applied(
            read.settings, state.source, state.rows, state.counter, read.unread
        )

    def stored(self, rows: dict[str, StoredSetting]) -> Read:
        """What ``rows`` make of the settings with the database as their
        source, also while the configuration is it."""
        return applying(self.start, "database", rows, self._seals)

    def together(self, applied: Applied, rows: list[StoredSetting]) -> None:
        """Refuses ``rows`` where they do not hold together with those of
        ``applied`` that stay: written so, the next start would refuse
        them."""
        after = self.stored({**applied.rows, **{row.name: row for row in rows}})
        if after.unread:
            raise BadRequestError(
                "; ".join(after.problems) or unread_said(after.unread)
            )

    def moved(self) -> None:
        """The store was written here: the counter is asked at the next
        look."""
        self._looked_at = None

    def row(self, name: str, value: str | None, origin: str) -> StoredSetting:
        """A row of the store: its value as JSON, None for the default."""
        return StoredSetting(name, value, origin, self._clock())

    def from_configuration(self, name: str) -> StoredSetting:
        """The row that takes ``name`` as the configuration names it, at
        its default where it names nothing."""
        named = self.named(name)
        if named is None:
            return self.row(name, None, "default")
        return self.row(name, json.dumps(as_json(named)), "outside")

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
