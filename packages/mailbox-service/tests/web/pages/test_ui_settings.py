"""The settings that apply in the configuration UI: a card per group for
a user with ``get_settings``, and the forms that change those of
connected apps once the database is their source. A change that weakens
a guard asks for the password once more, one that ends something asks
in a dialog alone."""

from __future__ import annotations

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
        "Limits and sessions",
        "Retention",
        "Connected apps",
        "Sync and delivery",
        "Sign-in with Microsoft and Google",
    ):
        assert f"<h2>{title}</h2>" in page
    # Forms in the card of connected apps alone.
    main = page.split("<main", 1)[-1].split("</main>", 1)[0]
    cards = [
        part.split("</section>", 1)[0] for part in main.split('<section class="card">')
    ]
    assert [card for card in cards if "<form" in card or "data-dialog" in card] == [
        card for card in cards if "<h2>Connected apps</h2>" in card
    ]
    assert "experimental" in main
    assert "Read at the start" in main


def test_each_value_says_where_it_comes_from(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    audit = page.split("Days an audit record is kept", 1)[1].split("</dd>", 1)[0]
    assert "30" in audit and "set outside" in audit
    assert "MAILBOX_SERVICE_AUDIT_DAYS" in audit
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
