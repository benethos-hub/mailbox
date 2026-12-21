"""Roles as templates on the pages: a role's grant without an account."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant

from ...conftest import ADMIN
from ...ui_helpers import post


def test_the_editor_of_a_role_keeps_a_grant_without_an_account(
    ui: TestClient, services: Services
) -> None:
    page = ui.get("/ui/roles/new").text
    assert "In a role a grant may name no account: it gives nothing then." in page
    created = post(
        ui, "/ui/roles", {"id": "reader", "grants": "1", "g0_allow": "mail.read"}
    )
    assert "Role reader created." in created.text
    assert services.roles.get_role(ADMIN, "reader").grants == [
        Grant(accounts=[], allow=["mail.read"])
    ]
    assert "it gives nothing then" in ui.get("/ui/roles/reader").text


def test_the_editor_of_a_user_still_asks_for_an_account(
    ui: TestClient, services: Services
) -> None:
    refused = post(
        ui, "/ui/users", {"name": "anna", "grants": "1", "g0_allow": "mail.read"}
    )
    assert refused.status_code == 400
    assert "a grant needs at least one account" in refused.text
    assert all(u.name != "anna" for u in services.users.list_users(ADMIN))


def test_the_effective_rights_show_nothing_of_a_grant_without_an_account(
    ui: TestClient, services: Services, account_id: str
) -> None:
    services.roles.create_role(
        ADMIN,
        "mixed",
        [
            Grant(accounts=[account_id], allow=["mail.read"]),
            Grant(accounts=[], allow=["send"]),
        ],
    )
    held = services.users.create_user(ADMIN, "held", ["mixed"], [])
    page = ui.get(f"/ui/users/{held.id}").text
    effective = page.split("Effective rights", 1)[1].split("<h2>Change</h2>", 1)[0]
    assert '<span class="tag accent">mail.read</span>' in effective
    assert '<span class="tag accent">send</span>' not in effective
    assert "reads and sends anywhere" not in effective
