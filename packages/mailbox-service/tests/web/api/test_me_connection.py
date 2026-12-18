"""``/v1/me`` names the connected app a caller came through, with the
addresses its token was made for, so an MCP instance can tell a token
made for itself from one made for another (CONCEPT 7.9)."""

from __future__ import annotations

import asyncio

import pytest

from ...conftest import admin_bearer
from .connect_helpers import MCP, Connected

ELSEWHERE = "https://elsewhere.example.org/mcp"


@pytest.fixture
def door() -> Connected:
    return Connected()


def _bearer_for(door: Connected, audience: tuple[str, ...]) -> dict[str, str]:
    door.server.register("Reader app", ("https://claude.example/back",), "app-1")
    consent = door.server.start_consent("app-1", door.user_id)
    asyncio.run(door.server.accept_consent(consent, ("mail",), (MCP,)))
    token = door.server.issue(door.user_id, "app-1", audience)
    return {"Authorization": f"Bearer {token.get_secret_value()}"}


def test_an_api_token_names_no_connection(door: Connected) -> None:
    me = door.client.get("/v1/me", headers=admin_bearer(door.services))
    assert me.status_code == 200
    assert me.json()["connection"] is None


def test_a_connection_names_its_app_and_its_addresses(door: Connected) -> None:
    me = door.client.get("/v1/me", headers=_bearer_for(door, (MCP,)))
    assert me.status_code == 200
    assert me.json()["user_id"] == door.user_id
    assert me.json()["connection"] == {
        "app_id": "app-1",
        "app_name": "Reader app",
        "resources": [MCP],
    }


def test_an_address_the_service_does_not_take_is_never_named(
    door: Connected,
) -> None:
    me = door.client.get("/v1/me", headers=_bearer_for(door, (ELSEWHERE, MCP)))
    assert me.json()["connection"]["resources"] == [MCP]


def test_the_kept_answer_names_the_addresses_too(door: Connected) -> None:
    headers = _bearer_for(door, (MCP,))
    door.client.get("/v1/me", headers=headers)
    door.server.away = True
    me = door.client.get("/v1/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["connection"]["resources"] == [MCP]
