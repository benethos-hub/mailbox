"""The search of the page Settings: the settings whose words hold a
text, each under its group, never by a secret."""

from __future__ import annotations

from typing import cast

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.auth import AuthService
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.settings import (
    LiveSettings,
    SettingsView,
    ShownSettings,
)
from benethos_mailbox_service.web.pages import settings_search as search
from benethos_mailbox_service.web.pages.settings_search import (
    LONGEST,
    group_words,
    matching,
    narrowed,
    setting_words,
)

ADMIN = Access("usr_a", "admin", [], service=["admin"])
NEVER_SHOWN = "a-secret-never-searched"


def _shown() -> ShownSettings:
    settings = Settings(
        storage="memory",
        audit_days=30,
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(NEVER_SHOWN),
        connect_resources=["https://mcp.example.org/mcp"],
    )
    live = LiveSettings(settings, InMemorySettingsRepository(), ActivityLog())
    live.take_once()
    # Showing confirms nothing: no sign-in behind it.
    return SettingsView(live, cast(AuthService, object())).shown(ADMIN)


def _found(text: str) -> dict[str, list[str]]:
    return {
        group.name: [setting.name for setting in group.settings]
        for group in matching(_shown(), text).groups
    }


def test_nothing_asked_lists_everything() -> None:
    assert matching(_shown(), "  ") == _shown()


def test_a_label_a_help_a_name_and_a_variable_match_case_ignored() -> None:
    assert _found("AUDIT RECORD") == {"retention": ["audit_days"]}
    assert _found("doubled after each") == {
        "delivery": ["webhook_first_retry"],
        "sync": ["imap_first_pause"],
    }
    assert _found("sessions_per") == {"sign_in": ["sessions_per_user"]}
    assert _found("MAILBOX_SERVICE_LINK_SEC") == {"mail": ["link_seconds"]}


def test_a_value_matches_a_list_entry_by_entry() -> None:
    assert _found("mcp.example") == {"connect": ["connect_resources"]}
    assert "retention" in _found("30")


def test_a_group_title_or_description_lists_the_whole_group() -> None:
    found = _found("keeps its records")
    assert found == {"retention": ["changes_days", "audit_days"]}


def test_a_secret_is_never_searched() -> None:
    assert _found(NEVER_SHOWN) == {}
    assert _found("not set") == {}


def test_a_long_text_is_cut_not_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    assert LONGEST == 100
    monkeypatch.setattr(search, "LONGEST", len("audit record"))
    assert _found("audit record, and the rest is cut") == {"retention": ["audit_days"]}


def test_narrowed_to_one_group_and_to_the_settings_not_at_their_default() -> None:
    shown = _shown()
    one = narrowed(shown, "retention", moved=False)
    assert [g.name for g in one.groups] == ["retention"]
    assert len(one.groups[0].settings) == len(
        next(g for g in shown.groups if g.name == "retention").settings
    )
    moved = narrowed(shown, "", moved=True)
    names = {s.name for g in moved.groups for s in g.settings}
    assert {"audit_days", "oauth_google_client_id"} <= names
    assert "changes_days" not in names
    assert all(g.settings for g in moved.groups)
    assert narrowed(shown, "", moved=False) == shown
    assert narrowed(shown, "sign_in", moved=True).groups == ()


@pytest.mark.parametrize("text", ["audit record", "30", "mcp.example", "keeps its"])
def test_the_words_of_the_page_find_what_the_search_finds(text: str) -> None:
    shown = _shown()
    wanted = text.casefold()
    by_words = {
        group.name: [s.name for s in group.settings if wanted in setting_words(s)]
        if wanted not in group_words(group)
        else [s.name for s in group.settings]
        for group in shown.groups
    }
    assert {name: hits for name, hits in by_words.items() if hits} == _found(text)
    assert all(
        NEVER_SHOWN not in setting_words(s) for g in shown.groups for s in g.settings
    )
