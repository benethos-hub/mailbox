"""A connected app calls the API with the token its authorization server
gave it (CONCEPT 7.9): any bearer that is no API token goes there, a
refusal reads as that of a wrong API token, the server away answers 503,
and the requests count per user and app."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.errors import ConnectError, ConnectUnavailableError
from benethos_mailbox_service.web.errors import retry_after, status_of

from ...conftest import ADMIN, CHEAP, admin_bearer

MCP = "https://mcp.example.org/mcp"


class Connected:
    def __init__(self, **settings: Any) -> None:
        self.server = MemoryAuthorizationServer()
        chosen = Settings(
            storage="memory",
            sync_interval=0,
            connect_resources=[MCP],
            connect_second_factor=False,
            **settings,
        )
        self.services: Services = build_services(
            chosen, password_hasher=CHEAP, authorization=self.server
        )
        admin_bearer(self.services)
        user = self.services.users.create_user(ADMIN, "reader", [], [], ui_sign_in=True)
        self.user_id = user.id
        self.services.auth.passwords.keep(user.id, "hashed", must_change=False)
        self.client = TestClient(create_app(chosen, self.services))

    def bearer(self, app_id: str = "app-1") -> dict[str, str]:
        self.server.register(app_id, ("https://claude.example/back",), app_id)
        consent = self.server.start_consent(app_id, self.user_id)
        asyncio.run(self.server.accept_consent(consent, ("mail",), (MCP,)))
        token = self.server.issue(self.user_id, app_id, (MCP,))
        return {"Authorization": f"Bearer {token.get_secret_value()}"}


@pytest.fixture
def connected() -> Connected:
    return Connected()


def test_the_token_of_a_connection_reaches_the_api(connected: Connected) -> None:
    answer = connected.client.get("/v1/me", headers=connected.bearer())
    assert answer.status_code == 200
    assert answer.json()["user_id"] == connected.user_id


def test_a_refused_token_reads_as_a_wrong_api_token(connected: Connected) -> None:
    wrong = connected.client.get(
        "/v1/me", headers={"Authorization": "Bearer not-a-token"}
    )
    api_token = connected.client.get(
        "/v1/me", headers={"Authorization": "Bearer mbx_" + "x" * 40}
    )
    assert wrong.status_code == api_token.status_code == 401
    assert wrong.json() == api_token.json()
    assert wrong.headers["www-authenticate"] == "Bearer"


def test_an_ended_connection_is_refused(connected: Connected) -> None:
    bearer = connected.bearer()
    asyncio.run(connected.server.end(connected.user_id, "app-1"))
    assert connected.client.get("/v1/me", headers=bearer).status_code == 401


def test_the_server_away_answers_503_with_a_time_to_wait(
    connected: Connected,
) -> None:
    connected.server.away = True
    answer = connected.client.get("/v1/me", headers={"Authorization": "Bearer t"})
    assert answer.status_code == 503
    assert answer.json()["error"]["code"] == "service_unavailable"
    assert answer.headers["retry-after"] == "30"


def test_an_api_token_never_goes_to_the_server(connected: Connected) -> None:
    connected.server.away = True
    bearer = admin_bearer(connected.services)
    assert connected.client.get("/v1/me", headers=bearer).status_code == 200


def test_requests_count_per_user_and_app() -> None:
    connected = Connected(rate_limit_per_minute=4)
    first, second = connected.bearer("app-1"), connected.bearer("app-2")
    for _ in range(2):
        assert connected.client.get("/v1/me", headers=first).status_code == 200
    assert connected.client.get("/v1/me", headers=first).status_code == 429
    assert connected.client.get("/v1/me", headers=second).status_code == 200


def test_an_answer_of_the_server_not_understood_is_a_bad_gateway() -> None:
    assert status_of(ConnectError("the authorization server refused")) == 502
    away = ConnectUnavailableError(12)
    assert (status_of(away), retry_after(away)) == (503, 12)
