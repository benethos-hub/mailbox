"""The section Connected apps on a user's page: shown while the service
names an authorization server, to the user itself and to a caller who
covers the user, an app ended from it, and the server away without
taking the page down."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import Grant

from ...conftest import ADMIN, CHEAP, browser_admin, browser_user
from ...ui_helpers import post, sign_in

MCP = "https://mcp.example.org/mcp"
READ = Grant(accounts=["*"], allow=["mail.read"])


class Apps:
    def __init__(self) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("Claude <b>", ("https://claude.example/back",), "app-1")
        self.settings = Settings(
            storage="memory",
            sync_interval=0,
            connect_resources=[MCP],
            connect_second_factor=False,
        )
        self.services: Services = build_services(
            self.settings, password_hasher=CHEAP, authorization=self.server
        )
        # Its own page asks for reading users, as its tokens do.
        self.owner, self.password = browser_user(
            self.services, READ, service=["users.read"], name="owner"
        )
        found = self.services.auth.user_named("owner")
        assert found is not None
        self.user_id = found.id
        consent = self.server.start_consent("app-1", self.user_id)
        asyncio.run(self.server.accept_consent(consent, ("mail",), (MCP,)))

    def client(self, name: str, password: str) -> TestClient:
        client = TestClient(create_app(self.settings, self.services))
        sign_in(client, name, password)
        return client

    def page(self, client: TestClient) -> str:
        return client.get(f"/ui/users/{self.user_id}?tab=access").text


@pytest.fixture
def apps() -> Apps:
    return Apps()


def test_a_user_sees_and_ends_its_own_connected_apps(apps: Apps) -> None:
    client = apps.client(apps.owner, apps.password)
    page = apps.page(client)
    assert "Connected apps" in page
    # The name the app gave itself, escaped as any text.
    assert "Claude &lt;b&gt;" in page
    assert "claude.example" in page
    assert f"/ui/users/{apps.user_id}/connections/app-1/end" in page
    answer = post(client, f"/ui/users/{apps.user_id}/connections/app-1/end")
    assert answer.status_code == 200
    assert "Connection to Claude &lt;b&gt; ended." in answer.text
    assert asyncio.run(apps.server.connections(apps.user_id)) == []
    empty = apps.page(client)
    assert "No app connected. An app connects from its own side: it sends" in empty


def test_an_administrator_ends_another_users_app(apps: Apps) -> None:
    client = apps.client(*browser_admin(apps.services))
    page = apps.page(client)
    assert "Claude &lt;b&gt;" in page
    post(client, f"/ui/users/{apps.user_id}/connections/app-1/end")
    assert asyncio.run(apps.server.connections(apps.user_id)) == []


def test_reading_users_shows_the_apps_without_the_button(apps: Apps) -> None:
    client = apps.client(*browser_user(apps.services, READ, service=["users.read"]))
    page = apps.page(client)
    assert "Claude &lt;b&gt;" in page
    assert "/connections/app-1/end" not in page


def test_a_caller_who_does_not_cover_the_user_sees_no_apps(apps: Apps) -> None:
    client = apps.client(*browser_user(apps.services, service=["users.manage"]))
    page = apps.page(client)
    assert "Connected apps" not in page
    assert "Tokens" not in page


def test_the_server_away_leaves_the_page_standing(apps: Apps) -> None:
    client = apps.client(apps.owner, apps.password)
    apps.server.away = True
    answer = client.get(f"/ui/users/{apps.user_id}?tab=access")
    assert answer.status_code == 200
    assert "The authorization server does not answer" in answer.text
    assert "Tokens" in answer.text


def test_without_a_server_the_section_is_not_there(
    ui: TestClient, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "plain", [], [])
    page = ui.get(f"/ui/users/{user.id}?tab=access").text
    assert "Tokens" in page
    assert "Connected apps" not in page


def test_the_service_card_names_the_authorization_server(apps: Apps) -> None:
    client = apps.client(*browser_admin(apps.services))
    page = client.get("/ui").text
    assert "Authorization server" in page
    assert "answers" in page
    # No account yet: the card says so, and not that all is well.
    assert "No account is connected yet." in page
    apps.server.away = True
    page = client.get("/ui").text
    assert "does not answer" in page
    assert "No account is connected yet." not in page


def test_without_a_server_the_card_names_none(ui: TestClient) -> None:
    assert "Authorization server" not in ui.get("/ui").text
