"""The page Settings saved at once: one form for every setting changed
here, a Save that asks what would change, a dialog that lists each change
and asks the password once, and a value refused or a wrong password that
saves nothing and keeps what was typed (docs/mailbox-service/ui/pages.md
4.2)."""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.system.register import ENTRIES

from ...conftest import ADMIN, CHEAP, browser_admin, browser_user
from ...ui_helpers import post, sign_in

MCP = "https://mcp.example.org/mcp"
ADDED = "https://mcp-added.example.org/mcp"
HOST = "app.example.org"
DIALOG = 'aria-describedby="save-settings-text" data-open'


@pytest.fixture
def page_admin() -> Iterator[tuple[TestClient, Services, str]]:
    """The page as an administrator sees it, signed in, with the password."""
    settings = Settings(
        storage="memory", audit_days=30, connect_resources=[MCP], connect_loopback=True
    )
    services = build_services(settings, password_hasher=CHEAP)
    with TestClient(create_app(settings, services)) as client:
        name, password = browser_admin(services)
        sign_in(client, name, password)
        yield client, services, password


def _was(page: str, name: str) -> str:
    """The field of ``name`` as the page made it."""
    found = re.search(rf'name="was\.{name}" value="([^"]*)"', page)
    assert found, f"no field of {name} on the page"
    return html.unescape(found[1])


def _send(
    client: TestClient,
    typed: dict[str, list[str]],
    password: str | None = None,
    resets: tuple[str, ...] = (),
    follow_redirects: bool = True,
) -> httpx.Response:
    """The form as the page makes it, with ``typed`` in its fields: a Save
    without ``password``, a Confirm with it."""
    page = client.get("/ui/settings").text
    names = [*typed, *resets]
    data: dict[str, object] = {"held": names, "step": "review"}
    for name in names:
        data[f"was.{name}"] = _was(page, name)
    for name, values in typed.items():
        data[f"s.{name}"] = values
    for name in resets:
        data[f"reset.{name}"] = "1"
    if password is not None:
        data.update(step="save", password=password)
    return post(client, "/ui/settings", data, follow_redirects=follow_redirects)


def _open(page: str) -> list[str]:
    return re.findall(r'<details class="card" id="group-([a-z_]+)" open>', page)


def _changed(services: Services) -> list[str]:
    """The settings the audit names as changed, the newest first."""
    items = services.audit.list_activity(ADMIN, limit=50).items
    said = [i.detail for i in items if i.activity == "system.setting_changed"]
    return [re.findall(r"the setting ([a-z_]+)", detail)[0] for detail in said]


def test_a_save_lists_its_changes_and_asks_the_password_once(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    live = services.settings.live
    hosts = [*live.current().connect_redirect_hosts, HOST]
    typed = {
        "connect_loopback": [],
        "session_idle_hours": ["0.5"],
        "connect_redirect_hosts": hosts,
    }
    review = _send(client, typed)
    assert review.status_code == 200
    assert DIALOG in review.text
    assert "Save 3 changes?" in review.text
    assert "Your password confirms it is you." in review.text
    assert "A shorter time ends older sessions at their next request." in review.text
    # What was typed stays in the fields, marked, and nothing is saved yet.
    assert 'name="s.session_idle_hours" value="0.5"' in review.text
    assert review.text.count("data-changed-mark>") == 3
    assert live.current().session_idle_hours == 8
    wrong = _send(client, typed, "wrong")
    assert wrong.status_code == 400
    assert DIALOG in wrong.text and "notice err" in wrong.text
    assert 'name="s.session_idle_hours" value="0.5"' in wrong.text
    assert live.current().connect_loopback is True
    assert _changed(services) == []
    done = _send(client, typed, password)
    assert "3 settings changed." in done.text
    now = live.current()
    assert now.connect_loopback is False
    assert now.session_idle_hours == 0.5
    assert now.connect_redirect_hosts == hosts
    assert sorted(_changed(services)) == sorted(typed)


def test_a_refused_value_comes_back_marked_without_a_dialog(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    typed = {"session_idle_hours": ["soon"], "log_level": ["debug"]}
    refused = _send(client, typed, password)
    assert refused.status_code == 400
    assert "Nothing saved: 1 value is refused, marked below." in refused.text
    assert "soon is no number" in refused.text
    assert 'name="s.session_idle_hours" value="soon"' in refused.text
    assert "save-settings" not in refused.text
    assert _open(refused.text) == ["sign_in", "installation"]
    assert services.settings.live.current().log_level == "info"


def test_two_values_that_hold_only_together(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    live = services.settings.live
    alone = {"webhook_longest_retry": ["10"]}
    refused = _send(client, alone, password)
    assert "must not be shorter than webhook_first_retry" in refused.text
    assert live.current().webhook_longest_retry == 3600
    _send(client, {**alone, "webhook_first_retry": ["5"]}, password)
    assert live.current().webhook_longest_retry == 10
    assert live.current().webhook_first_retry == 5


def test_a_save_that_changes_nothing_asks_nothing(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, _ = page_admin
    done = _send(client, {"session_idle_hours": ["8.0"], "connect_loopback": ["1"]})
    assert "Nothing changed." in done.text
    assert _changed(services) == []


def test_a_number_shows_as_typed_and_compares_as_a_number(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, _ = page_admin
    page = client.get("/ui/settings").text
    assert _was(page, "session_idle_hours") == "8"
    assert 'data-default="8"' in page
    for same in ("8", "8.0", " 8.00 "):
        done = _send(client, {"session_idle_hours": [same]})
        assert "Nothing changed." in done.text, same
    review = _send(client, {"session_idle_hours": ["12"]})
    assert "<strong>Hours a session lives without a request</strong>: 8 to 12." in (
        review.text
    )
    assert _changed(services) == []


def test_a_field_says_its_rule_and_its_default(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, _, _ = page_admin
    page = client.get("/ui/settings").text
    assert '<span class="sub" id="r-sessions_per_user">A whole number, at least 1.' in (
        page
    )
    assert 'id="r-session_idle_hours">A number above 0.' in page
    assert 'aria-describedby="r-sessions_per_user"' in page
    assert "Reset to default (8)</button>" not in page  # 8 applies: no reset
    assert "Reset to default (off)</button>" in page  # connect_loopback is on
    refused = _send(client, {"sessions_per_user": ["0"]})
    assert refused.status_code == 400
    assert "Nothing saved: 1 value is refused, marked below." in refused.text
    assert "A whole number, at least 1.</" in refused.text
    assert "greater than or equal" not in refused.text
    assert 'id="e-s-sessions_per_user"' in refused.text


def test_each_change_says_when_it_applies(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    review = _send(client, {"audit_days": ["5"], "rate_limit_per_minute": ["0"]})
    assert (
        "Now 5 days. A shorter time removes the older records within the "
        "hour, which cannot be undone. 0 keeps every record."
    ) in review.text
    assert "0 switches the limit off. It applies from the next request." in review.text
    _send(client, {"audit_days": ["5"], "rate_limit_per_minute": ["0"]}, password)
    assert services.audit.days == 5
    assert services.settings.live.current().rate_limit_per_minute == 0
    second = _send(client, {"connect_second_factor": []})
    assert "Users without a second factor are refused" not in second.text
    _send(client, {"connect_second_factor": []}, password)
    again = _send(client, {"connect_second_factor": ["1"]})
    assert "Users without a second factor are refused" in again.text


def test_the_syncing_switched_off_and_a_pause_refused(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    _send(client, {"sync_interval": ["30"]}, password)
    review = _send(client, {"sync_interval": ["0"]})
    assert "0 switches the syncing off, a number on again." in review.text
    _send(client, {"sync_interval": ["0"]}, password)
    assert services.worker is not None and services.worker.state() is None
    refused = _send(client, {"imap_longest_pause": ["10"]}, password)
    assert "must not be shorter than imap_first_pause" in refused.text
    assert services.settings.live.current().imap_longest_pause == 900


def test_a_kind_of_account_is_added_and_taken_out(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    live = services.settings.live
    page = client.get("/ui/settings?open=accounts").text
    assert "None ticked: every kind can be connected." in page
    refused = _send(client, {"providers": ["fax"]}, password)
    assert "not a kind of account" in refused.text
    assert live.current().providers is None
    _send(client, {"providers": ["imap"]}, password)
    assert live.current().providers == ["imap"]
    review = _send(client, {"providers": []})
    assert "With none ticked, every kind can be connected." in review.text
    _send(client, {"providers": []}, password)
    assert live.current().providers == []


def test_the_kinds_of_account_are_ticked_not_typed(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    _send(client, {"providers": ["jmap", "imap"]}, password)
    page = client.get("/ui/settings?open=accounts").text
    field = page.split('data-setting="providers"', 1)[1].split("</dd>", 1)[0]
    assert 'data-kind="ticks"' in field and "data-list" not in field
    ticks = re.findall(r'value="(\w+)" data-tick( checked)?', field)
    assert [kind for kind, _ in ticks] == ["imap", "pop3", "jmap", "gmail", "microsoft"]
    assert [kind for kind, on in ticks if on] == ["imap", "jmap"]
    # The field as the page made it lists the kinds in the order of the
    # ticks, so the same ticks sent back change nothing.
    assert 'data-was="[&#34;imap&#34;, &#34;jmap&#34;]"' in field
    _send(client, {"providers": ["imap", "jmap"]}, password)
    assert services.settings.live.current().providers == ["jmap", "imap"]


def test_the_log_level_is_chosen_from_its_values(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    page = client.get("/ui/settings").text
    assert '<select name="s.log_level"' in page
    assert '<option value="info" selected>info</option>' in page
    refused = _send(client, {"log_level": ["loud"]}, password)
    assert "One of critical, error, warning, info, debug, trace." in refused.text
    _send(client, {"log_level": ["debug"]}, password)
    assert services.settings.live.current().log_level == "debug"


def test_an_mcp_server_added_and_the_one_of_the_file_kept(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    live = services.settings.live
    page = client.get("/ui/settings").text
    # The entry of the settings file shows without a field of its own.
    assert f'value="{MCP}"' not in page and MCP in page
    twice = _send(client, {"connect_resources": [MCP]}, password)
    assert f"The configuration names {MCP} already." in twice.text
    _send(client, {"connect_resources": [ADDED]}, password)
    assert live.current().connect_resources == [MCP, ADDED]
    review = _send(client, {"connect_resources": []})
    assert "Tokens for it are refused from the next request." in review.text
    _send(client, {"connect_resources": []}, password)
    assert live.current().connect_resources == [MCP]


def test_reset_to_default_and_take_from_the_settings_file(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, password = page_admin
    live = services.settings.live
    page = client.get("/ui/settings").text
    assert 'name="reset.connect_loopback"' in page
    review = _send(client, {}, resets=("connect_loopback",))
    assert "Save 1 change?" in review.text and ", its default." in review.text
    _send(client, {}, password, resets=("connect_loopback",))
    assert live.current().connect_loopback is False
    assert _changed(services) == ["connect_loopback"]
    page = client.get("/ui/settings").text
    assert "The configuration names yes." in page
    assert 'data-dialog="take-connect_loopback" data-own-step' in page
    take = "/ui/settings/connect_loopback/take"
    post(client, take, {})
    assert live.current().connect_loopback is False
    post(client, take, {"password": password})
    assert live.current().connect_loopback is True


def test_a_setting_not_confirmed_saves_without_the_password(
    page_admin: tuple[TestClient, Services, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, services, _ = page_admin
    name = "connect_loopback"
    monkeypatch.setitem(ENTRIES, name, replace(ENTRIES[name], confirm=False))
    review = _send(client, {name: []})
    dialog = review.text.split('id="save-settings"', 1)[1].split("</dialog>", 1)[0]
    assert 'name="password"' not in dialog
    assert "Each applies as it says." in dialog
    _send(client, {name: []}, "")
    assert services.settings.live.current().connect_loopback is False


def test_a_save_comes_back_with_its_group_open(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, _, password = page_admin
    saved = _send(client, {"connect_loopback": []}, password, follow_redirects=False)
    assert saved.headers["location"] == "/ui/settings?open=connect"
    both = {"connect_loopback": ["1"], "log_level": ["debug"]}
    two = _send(client, both, password, follow_redirects=False)
    assert two.headers["location"] == "/ui/settings"


def test_without_the_right_to_change_the_save_is_refused(
    page_admin: tuple[TestClient, Services, str],
) -> None:
    client, services, _ = page_admin
    page = client.get("/ui/settings").text
    was = _was(page, "connect_loopback")
    client.get("/ui/logout")
    client.cookies.clear()
    sign_in(client, *browser_user(services, service=["get_settings"]))
    page = client.get("/ui/settings").text
    assert 'id="settings-form"' not in page and "data-save-head" not in page
    data = {"held": "connect_loopback", "was.connect_loopback": was}
    refused = post(client, "/ui/settings", {**data, "step": "save", "password": "x"})
    assert refused.status_code == 403
    assert services.settings.live.current().connect_loopback is True


def test_a_change_from_a_number_that_is_not_finite_is_listed() -> None:
    settings = Settings(storage="memory", webhook_timeout=float("inf"))
    services = build_services(settings, password_hasher=CHEAP)
    with TestClient(create_app(settings, services)) as client:
        sign_in(client, *browser_admin(services))
        review = _send(client, {"webhook_timeout": ["10"]})
    assert review.status_code == 200
    assert "</strong>: inf to 10." in review.text
