"""The status names whether the authorization server of connected apps
answers, while the service names one: yes, no, and no for a server that
does not answer in time."""

from __future__ import annotations

import anyio
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.domain.system import status

from ...conftest import CHEAP, admin_bearer


def _answer(server: MemoryAuthorizationServer) -> object:
    settings = Settings(
        storage="memory",
        sync_interval=0,
        connect_resources=["https://mcp.example.org/mcp"],
    )
    services = build_services(settings, password_hasher=CHEAP, authorization=server)
    client = TestClient(create_app(settings, services))
    answer = client.get("/v1/status", headers=admin_bearer(services))
    assert answer.status_code == 200
    return answer.json()["authorization_server"]


def test_a_server_that_answers() -> None:
    assert _answer(MemoryAuthorizationServer()) is True


def test_a_server_away() -> None:
    server = MemoryAuthorizationServer()
    server.away = True
    assert _answer(server) is False


def test_a_server_that_hangs_is_not_waited_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hangs(self: MemoryAuthorizationServer) -> bool:
        await anyio.sleep(30)
        return True

    monkeypatch.setattr(status, "READY_SECONDS", 0.05)
    monkeypatch.setattr(MemoryAuthorizationServer, "ready", hangs)
    assert _answer(MemoryAuthorizationServer()) is False


def test_without_a_server_the_field_is_null(client: TestClient) -> None:
    assert client.get("/v1/status").json()["authorization_server"] is None
