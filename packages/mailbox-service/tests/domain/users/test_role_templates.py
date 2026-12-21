"""Roles as templates (PERMISSIONS.md 2): a grant of a role may name no
account and gives nothing then. A grant of a user names one."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, ProviderType, Role
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.users import Refused, is_template

from ...conftest import ADMIN, bearer_for, create_account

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


# --- what a template is -----------------------------------------------------------

_NONE = Grant(accounts=[], allow=["mail.read"])
_ONE = Grant(accounts=["acc_a"], allow=["mail.read"])
_EVERY = Grant(accounts=["*"], allow=["mail.read"])


@pytest.mark.parametrize(
    ("role", "template"),
    [
        (Role(id="r", grants=[_NONE]), True),
        (Role(id="r", grants=[_NONE, _NONE]), True),
        (Role(id="r"), False),
        (Role(id="r", grants=[_NONE, _ONE]), False),
        (Role(id="r", grants=[_EVERY]), False),
        (Role(id="r", grants=[_NONE], service=["webhooks.manage"]), False),
        (Role(id="r", service=["webhooks.manage"]), False),
    ],
    ids=[
        "no-account",
        "two-without",
        "empty",
        "one-names-an-account",
        "every-account",
        "a-right-of-the-service",
        "service-alone",
    ],
)
def test_a_template_names_no_account_and_no_right_of_the_service(
    role: Role, template: bool
) -> None:
    assert is_template(role) is template


# --- a role in use does not become a template -------------------------------------


def test_a_role_in_use_cannot_become_a_template(client: TestClient) -> None:
    client.post(
        "/v1/roles",
        json={"id": "readers", "grants": [{"accounts": ["*"], "allow": ["mail.read"]}]},
    )
    holder = client.post("/v1/users", json={"name": "anna", "roles": ["readers"]})
    refused = client.put("/v1/roles/readers", json={"grants": [NO_ACCOUNT]})
    assert refused.status_code == 409
    message = refused.json()["error"]["message"]
    assert holder.json()["id"] in message and "template" in message
    assert client.get("/v1/roles/readers").json()["grants"][0]["accounts"] == ["*"]
    # Empty, with a right of the service, or no longer held: no template
    # in use, so the change is made.
    assert client.put("/v1/roles/readers", json={}).status_code == 200
    with_service = {"grants": [NO_ACCOUNT], "service": ["webhooks.manage"]}
    assert client.put("/v1/roles/readers", json=with_service).status_code == 200
    client.patch(f"/v1/users/{holder.json()['id']}", json={"roles": []})
    assert (
        client.put("/v1/roles/readers", json={"grants": [NO_ACCOUNT]}).status_code
        == 200
    )


def test_an_account_removed_may_leave_a_role_in_use_a_template(
    services: Services,
) -> None:
    gone = create_account(services.accounts, ProviderType.MEMORY, "a@example.com")
    services.roles.create_role(
        ADMIN,
        "mixed",
        [Grant(accounts=[gone.id], allow=["mail.read"]), Grant(**NO_ACCOUNT)],
    )
    anna = services.users.create_user(ADMIN, "anna", ["mixed"], [])
    asyncio.run(services.accounts.delete(ADMIN, gone.id))
    assert is_template(services.roles.get_role(ADMIN, "mixed"))
    assert services.users.get_user(ADMIN, anna.id).roles == ["mixed"]


# --- a template is not given ------------------------------------------------------


def test_a_template_cannot_be_given(client: TestClient, services: Services) -> None:
    client.post("/v1/roles", json={"id": "tpl", "grants": [NO_ACCOUNT]})
    made = client.post("/v1/users", json={"name": "anna", "roles": ["tpl"]})
    assert made.status_code == 409
    assert "role tpl is a template" in made.json()["error"]["message"]
    anna = client.post("/v1/users", json={"name": "anna"}).json()
    given = client.patch(f"/v1/users/{anna['id']}", json={"roles": ["tpl"]})
    assert given.status_code == 409
    done = services.users.change_users(ADMIN, [anna["id"]], "give_role", "tpl")
    assert done.changed == []
    assert done.refused == [
        Refused(
            "anna",
            "role tpl is a template: it is loaded into a user's grants, not given",
        )
    ]
    assert services.users.get_user(ADMIN, anna["id"]).roles == []


def test_a_template_held_already_stays_until_it_is_taken(
    services: Services,
) -> None:
    gone = create_account(services.accounts, ProviderType.MEMORY, "a@example.com")
    services.roles.create_role(
        ADMIN,
        "mixed",
        [Grant(accounts=[gone.id], allow=["mail.read"]), Grant(**NO_ACCOUNT)],
    )
    services.roles.create_role(
        ADMIN, "readers", [Grant(accounts=["*"], allow=["mail.read"])]
    )
    anna = services.users.create_user(ADMIN, "anna", ["mixed"], [])
    asyncio.run(services.accounts.delete(ADMIN, gone.id))
    kept = services.users.update_user(
        ADMIN, anna.id, name="Anna", roles=["mixed", "readers"]
    )
    assert kept.roles == ["mixed", "readers"]
    taken = services.users.change_users(ADMIN, [anna.id], "take_role", "mixed")
    assert [u.roles for u in taken.changed] == [["readers"]]
    again = services.users.change_users(ADMIN, [anna.id], "give_role", "mixed")
    assert again.changed == [] and again.refused
