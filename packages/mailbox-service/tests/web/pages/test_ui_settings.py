"""The settings that apply in the configuration UI: a card per group for
a user with ``get_settings``, and the forms that change those of
connected apps once the database is their source. A change that weakens
a guard asks for the password once more, one that ends something asks
in a dialog alone."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.system.register import ENTRIES

from ...conftest import CHEAP, browser_admin, browser_user
from ...ui_helpers import post, sign_in

MCP = "https://mcp.example.org/mcp"
ADDED = "https://mcp-added.example.org/mcp"

# What stands in for a client secret here, never on the page.
NEVER_SHOWN = "never-shown-on-the-page"


@pytest.fixture
def running() -> Iterator[tuple[TestClient, Services]]:
    settings = Settings(
        storage="memory",
        audit_days=30,
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(NEVER_SHOWN),
        connect_resources=[MCP],
        connect_loopback=True,
    )
    services = build_services(settings, password_hasher=CHEAP)
    with TestClient(create_app(settings, services)) as client:
        yield client, services


def test_the_admin_sees_a_card_per_group(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    assert 'href="/ui/settings"' in client.get("/ui").text
    answer = client.get("/ui/settings")
    assert answer.status_code == 200
    page = answer.text
    assert 'href="/ui/settings" class="active"' in page
    for title in (
        "Sign-in and sessions",
        "Request limits",
        "Reading and sharing mail",
        "Retention",
        "Sending and webhooks",
        "Sync with the mail servers",
        "Connecting accounts",
        "Connected apps",
        "This installation",
    ):
        assert f"<h2>{title}</h2>" in page
    assert "How long the service keeps its records." in page
    # Forms that change something in the groups changed here alone.
    main = page.split("<main", 1)[-1].split("</main>", 1)[0]
    cards = [
        part.split("</details>", 1)[0]
        for part in main.split('<details class="card"')[1:]
    ]
    assert len(cards) == 9
    changed = [
        re.findall(r"<h2>(.*?)</h2>", c)[0]
        for c in cards
        if 'method="post"' in c or "data-dialog" in c
    ]
    assert changed == [
        "Sign-in and sessions",
        "Request limits",
        "Reading and sharing mail",
        "Retention",
        "Sending and webhooks",
        "Sync with the mail servers",
        "Connecting accounts",
        "Connected apps",
        "This installation",
    ]
    assert "experimental" in main
    assert "read at the start" in main


def test_each_value_says_where_it_comes_from(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    audit = page.split("Days an audit record is kept", 1)[1].split("</dd>", 1)[0]
    assert "30" in audit and "from the settings file" in audit
    assert "MAILBOX_SERVICE_AUDIT_DAYS" in audit
    client_id = page.split("Google: client id", 1)[1].split("</dd>", 1)[0]
    assert client_id.split("<dd>", 1)[1].split()[0] == "client.example.org"
    assert "set outside" in client_id
    changes = page.split("Days a change is kept", 1)[1].split("</dd>", 1)[0]
    assert "7" in changes and ">default<" in changes


def test_a_secret_shows_only_whether_it_is_set(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    google = page.split("Google: client secret", 1)[1].split("</dd>", 1)[0]
    assert "set" in google and "not set" not in google
    microsoft = page.split("Microsoft: client secret", 1)[1].split("</dd>", 1)[0]
    assert "not set" in microsoft
    assert NEVER_SHOWN not in page


def test_the_right_of_its_own_opens_the_page(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_user(services, service=["settings.manage"]))
    assert 'href="/ui/settings"' in client.get("/ui").text
    assert client.get("/ui/settings").status_code == 200


def test_hidden_and_refused_without_the_right(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_user(services, service=["users.manage", "metrics"]))
    assert 'href="/ui/settings"' not in client.get("/ui").text
    assert client.get("/ui/settings").status_code == 403


def _admin(running: tuple[TestClient, Services]) -> tuple[TestClient, Services, str]:
    client, services = running
    name, password = browser_admin(services)
    sign_in(client, name, password)
    return client, services, password


def test_switching_this_computer_asks_for_the_password_both_ways(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    url = "/ui/settings/connect_loopback/switch"
    assert 'id="switch-connect_loopback"' in client.get("/ui/settings").text
    for on in (False, True):
        refused = post(client, url, {"on": "1" if on else "", "password": "wrong"})
        assert "notice err" in refused.text
        assert live.current().connect_loopback is not on
        done = post(client, url, {"on": "1" if on else "", "password": password})
        assert "Setting changed." in done.text
        assert live.current().connect_loopback is on


def test_a_number_is_set_with_the_password(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    url = "/ui/settings/session_idle_hours/set"
    page = client.get("/ui/settings?open=sign_in").text
    assert 'id="set-session_idle_hours"' in page
    assert 'name="number" value="8.0" inputmode="decimal"' in page
    assert "A shorter time ends older sessions at their next request." in page
    refused = post(client, url, {"number": "0.5", "password": "wrong"})
    assert "notice err" in refused.text
    assert live.current().session_idle_hours == 8
    wrong = post(client, url, {"number": "soon", "password": password})
    assert "session_idle_hours" in wrong.text
    assert 'aria-describedby="set-session_idle_hours-text" data-open' in wrong.text
    assert live.current().session_idle_hours == 8
    done = post(client, url, {"number": "0.5", "password": password})
    assert "Setting changed." in done.text
    assert live.current().session_idle_hours == 0.5
    assert 'id="group-sign_in" open' in done.text


def test_a_limit_set_to_0_is_off_and_says_so(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    page = client.get("/ui/settings?open=requests").text
    assert "0 switches the limit off. It applies from the next request." in page
    url = "/ui/settings/rate_limit_per_minute/set"
    done = post(client, url, {"number": "0", "password": password})
    assert "Setting changed." in done.text
    assert live.current().rate_limit_per_minute == 0
    refused = post(client, url, {"number": "-1", "password": password})
    assert "notice err" in refused.text
    assert live.current().rate_limit_per_minute == 0


def test_a_shorter_retention_says_it_cannot_be_undone(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    page = client.get("/ui/settings?open=retention").text
    assert (
        "Now 30 days. A shorter time removes the older records within the "
        "hour, which cannot be undone. 0 keeps every record."
    ) in page
    url = "/ui/settings/audit_days/set"
    post(client, url, {"number": "5"})
    assert services.audit.days == 30
    done = post(client, url, {"number": "5", "password": password})
    assert "Setting changed." in done.text
    assert services.audit.days == 5


def test_the_longest_retry_names_the_first_when_shorter(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    url = "/ui/settings/webhook_longest_retry/set"
    refused = post(client, url, {"number": "10", "password": password})
    assert "must not be shorter than webhook_first_retry" in refused.text
    assert 'aria-describedby="set-webhook_longest_retry-text" data-open' in refused.text
    assert services.settings.live.current().webhook_longest_retry == 3600


def test_the_syncing_switched_off_and_the_pause_of_a_server(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    page = client.get("/ui/settings?open=sync").text
    assert "0 switches the syncing off, a number on again." in page
    assert "The watchers end within seconds at the next round" in page
    done = post(
        client, "/ui/settings/sync_interval/set", {"number": "0", "password": password}
    )
    assert "Setting changed." in done.text
    assert services.worker is not None and services.worker.state() is None
    url = "/ui/settings/imap_longest_pause/set"
    refused = post(client, url, {"number": "10", "password": password})
    assert "must not be shorter than imap_first_pause" in refused.text
    assert services.settings.live.current().imap_longest_pause == 900


def test_a_kind_of_account_is_added_by_its_name_alone(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    page = client.get("/ui/settings?open=accounts").text
    assert "none named, every kind" in page
    add = "/ui/settings/providers/add"
    refused = post(client, add, {"entry": "fax", "password": password})
    assert "not a kind of account" in refused.text
    assert live.current().providers is None
    post(client, add, {"entry": "imap", "password": password})
    assert live.current().providers == ["imap"]
    page = client.get("/ui/settings?open=accounts").text
    assert "With none named, every kind can be connected." in page
    remove = "/ui/settings/providers/remove"
    post(client, remove, {"entry": "imap", "at": "1", "password": password})
    assert live.current().providers == []


def test_the_log_level_is_chosen_from_its_values(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    page = client.get("/ui/settings?open=installation").text
    assert '<select id="f-choose-log_level-entry" name="choice"' in page
    assert '<option value="info" selected>info</option>' in page
    assert "It applies at once, to every line written after it." in page
    url = "/ui/settings/log_level/choose"
    refused = post(client, url, {"choice": "loud", "password": password})
    assert "log_level is one of critical, error" in refused.text
    done = post(client, url, {"choice": "debug", "password": password})
    assert "Setting changed." in done.text
    assert live.current().log_level == "debug"


def test_a_second_factor_switched_on_says_what_it_ends(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    url = "/ui/settings/connect_second_factor/switch"
    post(client, url, {"on": "", "password": password})
    assert live.current().connect_second_factor is False
    page = client.get("/ui/settings").text
    assert "Users without a second factor are refused" in page
    post(client, url, {"on": "1"})
    assert live.current().connect_second_factor is False
    post(client, url, {"on": "1", "password": password})
    assert live.current().connect_second_factor is True


def test_a_host_added_and_removed_with_the_password(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    before = list(live.current().connect_redirect_hosts)
    add = "/ui/settings/connect_redirect_hosts/add"
    refused = post(client, add, {"entry": "not a host", "password": password})
    assert "holds a value that is no host" in refused.text
    assert "data-open" in refused.text
    post(client, add, {"entry": "app.example.org", "password": password})
    added = [*before, "app.example.org"]
    assert live.current().connect_redirect_hosts == added
    remove = "/ui/settings/connect_redirect_hosts/remove"
    post(client, remove, {"entry": "app.example.org"})
    assert live.current().connect_redirect_hosts == added
    post(client, remove, {"entry": "app.example.org", "password": password})
    assert live.current().connect_redirect_hosts == before


def test_an_mcp_server_added_and_the_one_of_the_file_kept(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    post(
        client,
        "/ui/settings/connect_resources/add",
        {"entry": ADDED, "password": password},
    )
    assert live.current().connect_resources == [MCP, ADDED]
    page = client.get("/ui/settings").text
    assert "Tokens for it are refused from the next request." in page
    remove = "/ui/settings/connect_resources/remove"
    refused = post(client, remove, {"entry": MCP, "password": password})
    assert "it changes there" in refused.text
    post(client, remove, {"entry": ADDED, "password": password})
    assert live.current().connect_resources == [MCP]


def test_reset_to_default_and_take_from_the_settings_file(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    reset = "/ui/settings/connect_loopback/reset"
    post(client, reset)
    assert live.current().connect_loopback is True
    post(client, reset, {"password": password})
    assert live.current().connect_loopback is False
    page = client.get("/ui/settings").text
    assert "The settings file names yes." in page
    take = "/ui/settings/connect_loopback/take"
    post(client, take, {})
    assert live.current().connect_loopback is False
    post(client, take, {"password": password})
    assert live.current().connect_loopback is True


def test_a_setting_not_confirmed_asks_in_a_dialog_alone(
    running: tuple[TestClient, Services], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, services, _ = _admin(running)
    name = "connect_loopback"
    monkeypatch.setitem(ENTRIES, name, replace(ENTRIES[name], confirm=False))
    page = client.get("/ui/settings").text
    assert f'id="switch-{name}"' not in page
    assert "Switch off? It applies from the next request." in page
    post(client, f"/ui/settings/{name}/switch", {"on": ""})
    assert services.settings.live.current().connect_loopback is False


def test_the_import_takes_the_settings_into_the_database(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    live.use_file(HOST)
    page = client.get("/ui/settings").text
    assert "Take into the database" in page
    assert "/ui/settings/connect_loopback/switch" not in page
    post(client, "/ui/settings/import", {"password": password})
    assert live.latest().source == "database"
    assert "Take into the database" not in client.get("/ui/settings").text


def test_without_the_right_to_change_nothing_is_offered(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_user(services, service=["get_settings"]))
    page = client.get("/ui/settings").text
    assert "Connected apps" in page
    assert "/ui/settings/connect_loopback/switch" not in page
    post(client, "/ui/settings/connect_loopback/switch", {"on": ""})
    assert services.settings.live.current().connect_loopback is True


def _open(page: str) -> list[str]:
    """The groups the page shows open."""
    return re.findall(r'<details class="card" id="group-([a-z_]+)" open>', page)


def test_the_groups_are_folded_and_one_opens_by_its_name(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings").text
    assert _open(page) == []
    assert "7 settings, 0 not at their default." in page
    assert _open(client.get("/ui/settings?open=retention").text) == ["retention"]
    assert len(_open(client.get("/ui/settings?open=all").text)) == 9
    assert 'data-open-all><svg class="i"' in page and "#arrows-collapse" in page
    assert _open(client.get("/ui/settings?open=nothing").text) == []


def test_a_change_comes_back_with_its_group_open(
    running: tuple[TestClient, Services],
) -> None:
    client, _, password = _admin(running)
    url = "/ui/settings/connect_loopback/switch"
    saved = post(client, url, {"on": "", "password": password}, follow_redirects=False)
    assert saved.headers["location"] == "/ui/settings?open=connect"
    refused = post(client, url, {"on": "", "password": "wrong"})
    assert _open(refused.text) == ["connect"]
    assert "notice err" in refused.text


def test_a_failed_removal_opens_its_dialog_again(
    running: tuple[TestClient, Services],
) -> None:
    client, services, _ = _admin(running)
    [first, *_] = services.settings.live.current().connect_redirect_hosts
    url = "/ui/settings/connect_redirect_hosts/remove"
    refused = post(client, url, {"entry": first, "at": "1", "password": "wrong"})
    dialog = 'aria-describedby="remove-connect_redirect_hosts-1-text" data-open'
    assert dialog in refused.text
    assert _open(refused.text) == ["connect"]


def test_the_search_lists_the_settings_that_hold_a_text(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings", params={"q": "audit record"}).text
    assert _open(page) == ["retention"]
    assert "Days an audit record is kept" in page
    assert "Days a change is kept" not in page
    whole = client.get("/ui/settings", params={"q": "keeps its records"}).text
    assert "Days a change is kept" in whole
    assert "Open all" not in page
    secret = client.get("/ui/settings", params={"q": NEVER_SHOWN}).text
    assert "No setting holds these words." in secret
    none = client.get("/ui/settings", params={"q": "no such words at all"}).text
    assert "No setting holds these words." in none
    assert 'href="/ui/settings"' in none
