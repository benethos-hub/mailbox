"""Roles as templates (PERMISSIONS.md 2): a grant of a role may name no
account and gives nothing then. A grant of a user names one."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.rights import Access

from ...conftest import ADMIN, bearer_for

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


# --- a grant without an account gives nothing ----------------------------------


def _mixed(services: Services, account_id: str) -> None:
    """A role with a grant on the account and one on none, which would
    send, write and narrow to a folder."""
    services.roles.create_role(
        ADMIN,
        "mixed",
        [
            Grant(accounts=[account_id], allow=["mail.read"]),
            Grant(
                accounts=[],
                allow=["send", "mail.write", "drafts"],
                max_sends_per_day=3,
                recipients=["*@example.org"],
                folders=["inbox"],
            ),
        ],
    )


def _what(me: dict[str, Any]) -> dict[str, Any]:
    """What /v1/me says the caller may do, without who it is."""
    return {"accounts": me["accounts"], "operations": me["operations"]}


def test_a_held_grant_without_an_account_adds_nothing_to_me(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    _mixed(services, account_id)
    held = bearer_for(services, roles=["mixed"])
    plain = bearer_for(services, Grant(accounts=[account_id], allow=["mail.read"]))
    me = app_client.get("/v1/me", headers=held).json()
    assert _what(me) == _what(app_client.get("/v1/me", headers=plain).json())
    [account] = me["accounts"]
    assert "send_message" not in account["operations"]
    assert account["sending"] == []


def test_a_held_grant_without_an_account_adds_nothing_to_the_rights(
    services: Services, account_id: str
) -> None:
    _mixed(services, account_id)
    held = services.users.create_user(ADMIN, "held", ["mixed"], [])
    plain = services.users.create_user(
        ADMIN, "plain", [], [Grant(accounts=[account_id], allow=["mail.read"])]
    )
    mixed = services.users.rights_of(ADMIN, held.id)
    alone = services.users.rights_of(ADMIN, plain.id)
    assert mixed.accounts == alone.accounts
    assert mixed.operations == alone.operations
    assert not mixed.every_account
    access = Access.for_user(held, {r.id: r for r in services.roles.list_roles(ADMIN)})
    assert not access.anywhere("send_message")
    assert access.folder_scopes("get_message", account_id) is None
