"""The settings that apply in the configuration UI: a card per group,
read-only, for a user with ``get_settings``."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings

from ...conftest import CHEAP, browser_admin, browser_user
from ...ui_helpers import sign_in

# What stands in for a client secret here, never on the page.
NEVER_SHOWN = "never-shown-on-the-page"


@pytest.fixture
def running() -> Iterator[tuple[TestClient, Services]]:
    settings = Settings(
        storage="memory",
        audit_days=30,
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(NEVER_SHOWN),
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
    # Nothing to change here.
    assert "<form" not in page.split("<main", 1)[-1].split("</main>", 1)[0]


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
