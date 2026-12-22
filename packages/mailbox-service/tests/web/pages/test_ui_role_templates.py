"""Roles as templates on the pages: a role's grant without an account,
a template marked and left out where a role is given."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, ProviderType

from ...conftest import ADMIN, create_account
from ...ui_helpers import post

NONE = Grant(accounts=[], allow=["mail.read"])
EVERY = Grant(accounts=["*"], allow=["mail.read"])

# A role that names no account, as the lists and its page tag it.
TEMPLATE_TAG = (
    '<span class="tag" title="Names no account: nobody holds it, '
    'it fills the grants of a user">template</span>'
)


def _held_template(services: Services) -> str:
    """A role a user holds that an account removed left a template: the
    user's id."""
    gone = create_account(services.accounts, ProviderType.MEMORY, "a@example.com")
    services.roles.create_role(
        ADMIN, "left", [Grant(accounts=[gone.id], allow=["drafts"]), NONE]
    )
    holder = services.users.create_user(ADMIN, "holder", ["left"], [])
    asyncio.run(services.accounts.delete(ADMIN, gone.id))
    return holder.id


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
    assert "Each grant needs its accounts" in refused.text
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
    effective = page.split("Effective rights", 1)[1].split("<h2>Change rights", 1)[0]
    assert (
        '<span class="tag accent" '
        'title="read mail, folders, threads and attachments">mail.read</span>'
    ) in effective
    assert (
        '<span class="tag accent" title="send mail and see its outbox">send</span>'
        not in effective
    )
    assert "reads and sends anywhere" not in effective


# --- a template marked, and left out where a role is given --------------------------


def test_the_page_roles_tags_a_template(ui: TestClient, services: Services) -> None:
    services.roles.create_role(ADMIN, "tpl", [NONE])
    services.roles.create_role(ADMIN, "readers", [EVERY])
    page = ui.get("/ui/roles").text
    assert f">tpl</a> {TEMPLATE_TAG}</td>" in page
    assert ">readers</a></td>" in page


def test_the_page_of_a_template_says_what_it_is(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "tpl", [NONE])
    page = ui.get("/ui/roles/tpl").text
    assert f'<span class="right">{TEMPLATE_TAG}</span>' in page
    assert "It is loaded into the rights of a user" in page
    assert (
        '<span class="muted">on</span>\n  <span class="muted">no account</span>' in page
    )
    assert "stays with it until it is taken away" not in page
    services.roles.create_role(ADMIN, "readers", [EVERY])
    plain = ui.get("/ui/roles/readers").text
    assert "It is loaded into the rights of a user" not in plain
    assert "no account" not in plain.split("<h2>Change rights</h2>", 1)[0]


def test_a_template_held_still_shows_its_holder(
    ui: TestClient, services: Services
) -> None:
    _held_template(services)
    page = ui.get("/ui/roles/left").text
    assert "stays with it until it is taken away" in page
    assert ">holder</a>" in page


def test_a_template_is_no_tick_where_a_role_is_given(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "tpl", [NONE])
    services.roles.create_role(ADMIN, "readers", [EVERY])
    anna = services.users.create_user(ADMIN, "anna", [], [])
    for page in (ui.get("/ui/users/new").text, ui.get(f"/ui/users/{anna.id}").text):
        assert 'name="roles" value="readers"' in page
        assert 'name="roles" value="tpl"' not in page
    listed = ui.get("/ui/users").text
    assert '<option value="readers">' in listed
    assert '<option value="tpl">' not in listed


def test_a_template_held_stays_a_tick_to_be_taken(
    ui: TestClient, services: Services
) -> None:
    holder = _held_template(services)
    page = ui.get(f"/ui/users/{holder}").text
    assert 'name="roles" value="left" checked' in page
    assert '<option value="left">' in ui.get("/ui/users").text
    other = services.users.create_user(ADMIN, "other", [], [])
    assert 'name="roles" value="left"' not in ui.get(f"/ui/users/{other.id}").text
