"""Roles as templates (PERMISSIONS.md 2): a grant of a role may name no
account and gives nothing then. A grant of a user names one."""

from __future__ import annotations

from fastapi.testclient import TestClient

NO_ACCOUNT = {"accounts": [], "allow": ["mail.read"]}


def test_a_role_keeps_a_grant_without_an_account(client: TestClient) -> None:
    made = client.post("/v1/roles", json={"id": "readers", "grants": [NO_ACCOUNT]})
    assert made.status_code == 201
    assert made.json()["grants"][0]["accounts"] == []
    replaced = client.put(
        "/v1/roles/readers",
        json={"grants": [NO_ACCOUNT, {"accounts": ["*"], "allow": ["drafts"]}]},
    )
    assert replaced.status_code == 200
    assert [g["accounts"] for g in replaced.json()["grants"]] == [[], ["*"]]


def test_a_role_still_checks_the_names_of_its_rights(client: TestClient) -> None:
    refused = client.post(
        "/v1/roles",
        json={"id": "x", "grants": [{"accounts": [], "allow": ["mail.all"]}]},
    )
    assert refused.status_code == 400
    assert client.get("/v1/roles").json() == []


def test_a_grant_of_a_user_still_names_an_account(client: TestClient) -> None:
    made = client.post("/v1/users", json={"name": "anna"})
    changed = client.patch(
        f"/v1/users/{made.json()['id']}", json={"grants": [NO_ACCOUNT]}
    )
    assert changed.status_code == 400
    assert "at least one account" in changed.json()["error"]["message"]
