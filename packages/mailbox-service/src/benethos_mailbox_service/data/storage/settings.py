"""The settings the database rules once it is their source
(docs/mailbox-service/concept/settings.md): a row per setting, the
source of the installation, and a counter that every write raises, so a
running service sees a change made beside it.

It only stores. The domain says which settings it holds, checks a value
and turns it into the text of a row, or seals a secret.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from ...errors import ConflictError
from .webhooks import Sealed

# Why a write is refused that was worked out from older settings.
MOVED = "the settings were changed meanwhile: look at them and try again"

# Where the changeable settings come from: the database, or the
# environment and the settings file, one word for both.
Source = Literal["database", "configuration"]


@dataclass(frozen=True, slots=True)
class StoredSetting:
    """One setting: its value as JSON, None while the default applies,
    and where it came from (``default``, ``outside`` or ``changed``). A
    secret has no value: ``sealed`` holds it, None while none is set."""

    name: str
    value: str | None
    origin: str
    changed_at: datetime
    sealed: Sealed | None = None


@dataclass(frozen=True, slots=True)
class SettingsState:
    """Everything stored at once: the source, the rows by name, and the
    counter they were read at."""

    source: Source
    rows: dict[str, StoredSetting]
    counter: int


class SettingsRepository(Protocol):
    def state(self) -> SettingsState:
        """The source, the rows and the counter, read together."""
        ...

    def counter(self) -> int:
        """How often settings or their source were written, 0 before the
        first."""
        ...

    def write(
        self,
        rows: Sequence[StoredSetting],
        *,
        source: Source | None = None,
        at: int | None = None,
    ) -> None:
        """The rows, each in place of one of its name, a sealed value with
        it or none, and ``source`` when given, with the counter raised, in
        one transaction. ``at``: the counter the rows were worked out at,
        ConflictError when another write raised it since."""
        ...


class InMemorySettingsRepository:
    """A storage in memory is a new installation: the database is the
    source from the start."""

    def __init__(self) -> None:
        self._source: Source = "database"
        self._rows: dict[str, StoredSetting] = {}
        self._counter = 0

    def state(self) -> SettingsState:
        return SettingsState(self._source, dict(self._rows), self._counter)

    def counter(self) -> int:
        return self._counter

    def write(
        self,
        rows: Sequence[StoredSetting],
        *,
        source: Source | None = None,
        at: int | None = None,
    ) -> None:
        if at is not None and at != self._counter:
            raise ConflictError(MOVED)
        for row in rows:
            self._rows[row.name] = row
        if source is not None:
            self._source = source
        self._counter += 1
