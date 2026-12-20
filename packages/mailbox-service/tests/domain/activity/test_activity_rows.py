"""The lines of connected apps in docs/mailbox-service/logging/activities.md
5.2: a row for each activity of the catalogue's module connect."""

from __future__ import annotations

from benethos_mailbox_service.domain.activity.catalogue import connect

from ...source_helpers import REPOSITORY
from .activity_helpers import activities

ACTIVITIES_MD = REPOSITORY / "docs" / "mailbox-service" / "logging" / "activities.md"
# Words each activity's row holds, by the activity's name.
ROW_OF = {
    "made": "connected app N (A), back to H",
    "denied": "did not allow app N (A)",
    "app_refused": "started app N (A), refused",
    "user_refused": "may not connect app N (A)",
    "ended": "ended the connection of app N (A) of U",
    "gone_with_user": "ended K connections of deleted U",
    "apps_removed": "registered app(s) that no connection named",
}


def test_each_activity_of_connected_apps_has_its_row() -> None:
    """A new activity of connected apps gets a row in 5.2 and its words
    here, so the document keeps every line the service writes."""
    names = {cls.name for cls in activities() if cls.__module__ == connect.__name__}
    assert names == set(ROW_OF)
    text = ACTIVITIES_MD.read_text(encoding="utf-8")
    section = text.partition("### 5.2")[2].partition("\n### ")[0]
    rows = [row for row in section.splitlines() if row.startswith("| ")]
    for name, words in ROW_OF.items():
        assert any(words in row for row in rows), name
