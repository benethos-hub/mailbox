"""The connected apps of a user through the API: listed and paged, ended
with the app's tokens refused at once, gone with a deleted user, and no
such resource while the service names no authorization server."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from ...conftest import admin_bearer, bearer_for
from .connect_helpers import Connected


@pytest.fixture
def apps() -> Connected:
    return Connected()


def _path(apps: Connected, app_id: str | None = None) -> str:
    path = f"/v1/users/{apps.user_id}/connections"
    return path if app_id is None else f"{path}/{app_id}"


def test_a_user_lists_its_own_connections(apps: Connected) -> None:
    mine = apps.bearer()
    apps.bearer("app-2")
    answer = apps.client.get(_path(apps), headers=mine)
    assert answer.status_code == 200
    items = answer.json()["items"]
    assert [(c["app_id"], c["name"], c["hosts"]) for c in items] == [
        ("app-1", "app-1", ["claude.example"]),
        ("app-2", "app-2", ["claude.example"]),
    ]
    assert all(c["since"] for c in items)
    assert answer.json()["next_cursor"] is None


def test_connections_are_paged(apps: Connected) -> None:
    apps.bearer()
    apps.bearer("app-2")
    admin = admin_bearer(apps.services)
    first = apps.client.get(_path(apps), params={"limit": 1}, headers=admin)
    cursor = first.json()["next_cursor"]
    assert [c["app_id"] for c in first.json()["items"]] == ["app-1"]
    second = apps.client.get(
        _path(apps), params={"limit": 1, "cursor": cursor}, headers=admin
    )
    assert [c["app_id"] for c in second.json()["items"]] == ["app-2"]
    assert second.json()["next_cursor"] is None


def test_an_ended_connection_refuses_its_token_at_once(apps: Connected) -> None:
    mine = apps.bearer()
    assert apps.client.get("/v1/me", headers=mine).status_code == 200
    ended = apps.client.delete(
        _path(apps, "app-1"), headers=admin_bearer(apps.services)
    )
    assert ended.status_code == 204
    assert apps.client.get("/v1/me", headers=mine).status_code == 401
    assert (
        apps.client.get(_path(apps), headers=admin_bearer(apps.services)).json()[
            "items"
        ]
        == []
    )


def test_reading_users_lists_but_does_not_end(apps: Connected) -> None:
    apps.bearer()
    reader = bearer_for(apps.services, service=["users.read"])
    listed = apps.client.get(_path(apps), headers=reader)
    assert listed.status_code == 200
    refused = apps.client.delete(_path(apps, "app-1"), headers=reader)
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "forbidden"


def test_an_app_not_connected_is_not_found(apps: Connected) -> None:
    answer = apps.client.delete(
        _path(apps, "app-9"), headers=admin_bearer(apps.services)
    )
    assert answer.status_code == 404
    assert answer.json()["error"]["code"] == "not_found"


def test_a_deleted_users_connections_end_with_it(apps: Connected) -> None:
    mine = apps.bearer()
    admin = admin_bearer(apps.services)
    deleted = apps.client.delete(f"/v1/users/{apps.user_id}", headers=admin)
    assert deleted.status_code == 204
    assert apps.client.get("/v1/me", headers=mine).status_code == 401
    assert asyncio.run(apps.server.connections(apps.user_id)) == []


def test_without_an_authorization_server_there_are_none(client: TestClient) -> None:
    for answer in (
        client.get("/v1/users/usr_x/connections"),
        client.delete("/v1/users/usr_x/connections/app-1"),
    ):
        assert answer.status_code == 404
        assert answer.json()["error"]["code"] == "not_found"
