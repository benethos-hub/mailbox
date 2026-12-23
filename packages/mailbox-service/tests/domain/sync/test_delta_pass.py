"""What one delta pass makes of the folders it asked, alone."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from benethos_mailbox_service.data.providers import FolderChanges
from benethos_mailbox_service.data.providers.base import ChangedMessage
from benethos_mailbox_service.domain.sync.passes import DeltaPass, DeltaState

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def test_a_forgotten_state_takes_nothing_back_of_what_a_folder_told() -> None:
    """A mail in two folders, the state of the second forgotten: it counts
    from the state of the folder that told it first."""
    came = NOW - timedelta(hours=2)
    found = FolderChanges("t", [ChangedMessage("m", came)])
    told = DeltaPass()
    told.add("inbox", found, DeltaState("s", NOW - timedelta(hours=3)), None)
    told.add("work", found, None, NOW - timedelta(hours=2))
    assert told.since == {"m": NOW - timedelta(hours=3)}
    assert told.outcome() == (["m"], [], [])
