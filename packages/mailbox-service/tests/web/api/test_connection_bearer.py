"""A connected app calls the API with the token its authorization server
gave it (CONCEPT 7.9): any bearer that is no API token goes there, a
refusal reads as that of a wrong API token, the server away answers 503,
and the requests count per user and app."""

from __future__ import annotations

import asyncio
import re
from typing import NoReturn

import httpx
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_common.values.secret import digest
from benethos_mailbox_service.assembly import build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import HydraAuthorizationServer
from benethos_mailbox_service.data.models import Grant, ProviderType
from benethos_mailbox_service.data.protocols import BesideClient
from benethos_mailbox_service.domain.activity import Actor
from benethos_mailbox_service.errors import ConnectError, ConnectUnavailableError
from benethos_mailbox_service.web.errors import retry_after, status_of

from ...conftest import ADMIN, CHEAP, admin_bearer, create_account
from .connect_helpers import MCP, Connected


@pytest.fixture
def connected() -> Connected:
    return Connected()


def test_the_token_of_a_connection_reaches_the_api(connected: Connected) -> None:
    answer = connected.client.get("/v1/me", headers=connected.bearer())
    assert answer.status_code == 200
    assert answer.json()["user_id"] == connected.user_id


def test_a_connection_reads_a_mailbox_with_its_users_rights(
    connected: Connected,
) -> None:
    accounts = connected.services.accounts
    mine = create_account(accounts, ProviderType.MEMORY, "me@example.com")
    create_account(accounts, ProviderType.MEMORY, "other@example.com")
    connected.services.users.update_user(
        ADMIN,
        connected.user_id,
        grants=[Grant(accounts=[mine.id], allow=["accounts.read"])],
    )
    answer = connected.client.get("/v1/accounts", headers=connected.bearer())
    assert answer.status_code == 200
    assert [a["id"] for a in answer.json()["items"]] == [mine.id]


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


def test_a_refresh_token_is_no_bearer() -> None:
    """Hydra answers a refresh token of a connection as active, with the
    same user, app and addresses. The API refuses it as a wrong token."""
    said: dict[str, object] = {
        "active": True,
        "token_use": "refresh_token",
        "client_id": "app-1",
        "ext": {"mailbox_resources": [MCP]},
    }
    hydra = HydraAuthorizationServer(
        "http://127.0.0.1:4445/",
        BesideClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=said))
        ),
    )
    chosen = Settings(
        storage="memory",
        sync_interval=0,
        connect_resources=[MCP],
        connect_second_factor=False,
    )
    services = build_services(chosen, password_hasher=CHEAP, authorization=hydra)
    admin_bearer(services)
    user = services.users.create_user(ADMIN, "reader", [], [], ui_sign_in=True)
    services.auth.passwords.keep(user.id, "hashed", must_change=False)
    said["sub"] = user.id
    answer = TestClient(create_app(chosen, services)).get(
        "/v1/me", headers={"Authorization": "Bearer a-refresh-token"}
    )
    assert answer.status_code == 401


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


def test_every_operation_documents_what_the_server_can_break(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A page of a proxy in place of the authorization server: each
    operation of the document answers a status it names."""
    connected = Connected(rate_limit_anonymous_per_minute=0)

    async def not_understood(*_: object) -> NoReturn:
        raise ConnectError("the authorization server answered no JSON")

    monkeypatch.setattr(connected.server, "token", not_understood)
    document = connected.client.get(
        "/v1/openapi.json", headers=admin_bearer(connected.services)
    ).json()
    asked = 0
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if "security" not in operation:
                continue
            url = re.sub(r"\{\w+\}", "x", path)
            answer = connected.client.request(
                method, url, headers={"Authorization": "Bearer t"}, json={}
            )
            named = operation["responses"]
            assert str(answer.status_code) in named, f"{method} {path}"
            assert answer.status_code == 502, f"{method} {path}"
            assert answer.json()["error"]["code"] == "connect_error"
            asked += 1
    assert asked > 60


def test_a_refusal_is_logged_and_audited_without_the_token(
    connected: Connected, caplog: pytest.LogCaptureFixture
) -> None:
    bearer = connected.bearer()
    token = bearer["Authorization"].removeprefix("Bearer ")
    connected.services.users.update_user(ADMIN, connected.user_id, disabled=True)
    connected.client.get("/v1/me", headers=bearer)
    connected.client.get("/v1/me", headers={"Authorization": "Bearer not-a-token"})
    said = [r.getMessage() for r in caplog.records]
    lines = [line for line in said if "token of a connection" in line]
    assert lines == [
        f"someone presented the token of a connection of app app-1 for "
        f"{connected.user_id} from testclient: its user may not connect",
    ]
    for text in (token, digest(token), "not-a-token", digest("not-a-token")):
        assert text not in caplog.text
    assert refused_rows(connected) == [(None, "app-1", "refused")]


def refused_rows(connected: Connected) -> list[tuple[str | None, str | None, str]]:
    kept = connected.services.audit.list_activity(ADMIN, limit=100, matching=None)
    return [
        (r.user_id, r.record, r.outcome)
        for r in kept.items
        if r.activity == "auth.connection_refused"
    ]


def test_a_bearer_the_server_does_not_know_leaves_no_trace(
    connected: Connected, caplog: pytest.LogCaptureFixture
) -> None:
    """As an API token the service does not know: no line, no row, but
    the address counts a failure each time, which stops API tokens."""
    answers = [
        connected.client.get(
            "/v1/me", headers={"Authorization": f"Bearer x{n:040d}"}
        ).status_code
        for n in range(12)
    ]
    assert answers == [401] * 12
    api_token = {"Authorization": "Bearer mbx_" + "x" * 40}
    assert connected.client.get("/v1/me", headers=api_token).status_code == 429
    assert refused_rows(connected) == []
    assert "token of a connection" not in caplog.text


def test_a_token_for_another_address_leaves_a_row(connected: Connected) -> None:
    connected.bearer()
    other = connected.server.issue(
        connected.user_id, "app-1", ("https://other.example.org/mcp",)
    )
    answer = connected.client.get(
        "/v1/me", headers={"Authorization": f"Bearer {other.get_secret_value()}"}
    )
    assert answer.status_code == 401
    assert refused_rows(connected) == [(None, "app-1", "refused")]


def test_the_audit_names_a_connection_as_one(connected: Connected) -> None:
    connected.services.users.update_user(
        ADMIN, connected.user_id, service=["users.read"]
    )
    connected.client.get("/v1/users", headers=connected.bearer())
    access = connected.services.auth.connected.access(connected.user_id, "app-1")
    assert access is not None
    assert Actor.of(access).credential == "connect:app-1"
    assert str(Actor.of(access)) == f"reader ({connected.user_id}, app app-1)"
