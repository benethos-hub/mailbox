"""The settings that apply as a caller sees them: grouped, with where
each value comes from, never a secret's value or the path of its file."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.auth import AuthService
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.rights.access import through_connection
from benethos_mailbox_service.domain.settings import LiveSettings, SettingsView, Shown
from benethos_mailbox_service.errors import ForbiddenError

ADMIN = Access("usr_a", "admin", [], service=["admin"])
READER = Access("usr_r", "reader", [], service=["settings.manage"])


def _view(settings: Settings) -> SettingsView:
    """The view on ``settings``, a new installation whose service took
    them at its start."""
    live = LiveSettings(settings, InMemorySettingsRepository(), ActivityLog())
    live.take_once()
    # Showing confirms nothing: no sign-in behind it.
    return SettingsView(live, cast(AuthService, object()))


def _shown(view: SettingsView, name: str) -> Shown:
    for group in view.shown(READER).groups:
        for setting in group.settings:
            if setting.name == name:
                return setting
    raise AssertionError(f"{name} not shown")


def test_the_nine_groups_with_their_settings() -> None:
    shown = _view(Settings(storage="memory")).shown(ADMIN)
    assert shown.source == "database"
    groups = shown.groups
    assert [group.name for group in groups] == [
        "sign_in",
        "requests",
        "mail",
        "retention",
        "delivery",
        "sync",
        "accounts",
        "connect",
        "installation",
    ]
    assert sum(len(group.settings) for group in groups) == 42
    assert all(group.description for group in groups)


def test_a_value_named_outside_says_so() -> None:
    view = _view(Settings(storage="memory", rate_limit_per_minute=5))
    named = _shown(view, "rate_limit_per_minute")
    assert (named.value, named.origin, named.kind) == (5, "outside", "integer")
    assert named.variable == "MAILBOX_SERVICE_RATE_LIMIT_PER_MINUTE"
    assert named.minimum == 0
    default = _shown(view, "audit_days")
    assert (default.value, default.origin) == (90, "default")


def test_bounds_choices_and_lists_come_from_the_fields() -> None:
    view = _view(Settings(storage="memory"))
    timeout = _shown(view, "webhook_timeout")
    assert (timeout.kind, timeout.exclusive_minimum) == ("number", 0)
    level = _shown(view, "log_level")
    assert level.choices is not None and "debug" in level.choices
    hosts = _shown(view, "connect_redirect_hosts")
    assert hosts.kind == "list" and isinstance(hosts.value, list)
    providers = _shown(view, "providers")
    assert (providers.value, providers.set) == (None, True)


def test_a_secret_shows_whether_it_is_set_never_its_value() -> None:
    plain = _view(Settings(storage="memory"))
    unset = _shown(plain, "oauth_google_client_secret")
    assert (unset.kind, unset.value, unset.set) == ("secret", None, False)
    assert unset.origin == "default"
    given = _view(
        Settings(
            storage="memory",
            oauth_google_client_id="client.example.org",
            oauth_google_client_secret=SecretStr("a-value-never-shown"),
        )
    )
    shown = _shown(given, "oauth_google_client_secret")
    assert (shown.value, shown.set, shown.origin) == (None, True, "outside")
    assert "a-value-never-shown" not in repr(given.shown(READER))


def test_a_secret_in_a_file_is_set_and_its_path_is_not_shown(
    tmp_path: Path,
) -> None:
    secret = tmp_path / "microsoft-secret"
    secret.write_text("x", encoding="utf-8")
    view = _view(
        Settings(
            storage="memory",
            oauth_microsoft_client_id="app-id",
            oauth_microsoft_client_secret_file=secret,
        )
    )
    shown = _shown(view, "oauth_microsoft_client_secret")
    assert (shown.value, shown.set, shown.origin) == (None, True, "outside")
    assert str(tmp_path) not in repr(view.shown(READER))


def test_a_caller_without_the_right_is_refused() -> None:
    view = _view(Settings(storage="memory"))
    with pytest.raises(ForbiddenError):
        view.shown(Access("usr_m", "monitor", [], service=["metrics"]))


def test_a_connected_app_is_refused_even_for_an_admin() -> None:
    view = _view(Settings(storage="memory"))
    connected = Access(
        "usr_a", "admin", [], through_connection("app-1"), service=["admin"]
    )
    with pytest.raises(ForbiddenError, match="app"):
        view.shown(connected)


def test_an_entry_not_shown_is_in_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    from benethos_mailbox_service.domain.settings import service as module

    hidden = tuple(
        replace(
            group,
            entries=tuple(
                replace(entry, shown=False)
                if entry.name == "rate_limit_per_minute"
                else entry
                for entry in group.entries
            ),
        )
        for group in module.GROUPS
    )
    monkeypatch.setattr(module, "GROUPS", hidden)
    shown = _view(Settings(storage="memory")).shown(ADMIN)
    names = [setting.name for group in shown.groups for setting in group.settings]
    assert "rate_limit_per_minute" not in names
    assert "rate_limit_anonymous_per_minute" in names
