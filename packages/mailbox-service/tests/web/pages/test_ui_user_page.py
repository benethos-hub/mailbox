"""A user's page in tabs, the grant editor in lines, and the batch of the
users list (docs/mailbox-service/UI.md 6.3)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.web.pages.grants import GROUP_NAMES, SERVICE_NAMES
from benethos_mailbox_service.web.pages.words import (
    RIGHTS_OF_THE_SERVICE,
    RIGHTS_ON_AN_ACCOUNT,
)

from ...conftest import ADMIN, browser_user
from ...ui_helpers import post, sign_in

READER = Grant(accounts=["*"], allow=["mail.read"])

# --- tabs -----------------------------------------------------------------------------


def test_the_tabs_split_rights_access_and_activity(
    ui: TestClient, services: Services
) -> None:
    bot = services.users.create_user(ADMIN, "bot", [], [])
    base = f"/ui/users/{bot.id}"
    rights = ui.get(base).text
    assert f'<a href="{base}?tab=rights" class="active" aria-current="page">' in rights
    assert "Effective rights" in rights
    assert "<h2>Change rights and sign-in</h2>" in rights
    assert "<h2>Tokens</h2>" not in rights
    access = ui.get(f"{base}?tab=access").text
    assert "<h2>Sign-in</h2>" in access and "<h2>Tokens</h2>" in access
    assert "Effective rights" not in access
    activity = ui.get(f"{base}?tab=activity").text
    assert "Recent activity" in activity
    # The Danger card stays below the tabs, on every one of them.
    for page in (rights, access, activity):
        assert "Delete user" in page
    # An unknown tab is Rights.
    assert "Effective rights" in ui.get(f"{base}?tab=nothing").text


def test_no_activity_tab_without_the_audit(
    app_client: TestClient, services: Services
) -> None:
    bot = services.users.create_user(ADMIN, "bot", [], [])
    sign_in(app_client, *browser_user(services, service=["users.read"]))
    page = app_client.get(f"/ui/users/{bot.id}?tab=activity").text
    assert "?tab=activity" not in page and "Effective rights" in page


def test_a_refused_change_comes_back_on_rights(
    ui: TestClient, services: Services
) -> None:
    bot = services.users.create_user(ADMIN, "bot", [], [])
    bad = {"grants": "1", "g0_accounts": "*", "g0_allow": "mail.read", "g0_max": "x"}
    refused = post(ui, f"/ui/users/{bot.id}?tab=access", bad)
    assert refused.status_code == 400
    assert "<h2>Change rights and sign-in</h2>" in refused.text


# --- the grant editor -----------------------------------------------------------------


def test_each_grant_is_a_line_with_its_pencil_and_bin(
    ui: TestClient, services: Services, account_id: str
) -> None:
    grant = Grant(accounts=[account_id], allow=["mail.read"], max_sends_per_day=5)
    bot = services.users.create_user(ADMIN, "bot", [], [grant])
    page = ui.get(f"/ui/users/{bot.id}").text
    line = page[page.index('<div class="grant-line">') :]
    line = line[: line.index('<div class="row-form')]
    assert "me@example.com" in line and "mail.read" in line and "5" in line
    assert 'aria-label="Change grant 1"' in line
    assert 'name="g0_remove" value="1" aria-label="Remove grant 1"' in line
    # The line says what its bin does, shown by the tick alone.
    assert "removed at Save · click the bin to keep it" in line
    # Its fields are folded under it, the new one folded at the top.
    assert '<div class="row-form" id="grant-0">' in page
    assert '<div class="row-form" id="grant-new">' in page
    removed = post(
        ui,
        f"/ui/users/{bot.id}",
        {
            "name": "bot",
            "grants": "2",
            "g0_accounts": account_id,
            "g0_allow": "mail.read",
            "g0_remove": "1",
        },
    )
    assert "Saved." in removed.text
    assert services.users.get_user(ADMIN, bot.id).grants == []


def test_without_a_grant_the_new_one_is_open(
    ui: TestClient, services: Services
) -> None:
    bot = services.users.create_user(ADMIN, "bot", [], [])
    page = ui.get(f"/ui/users/{bot.id}").text
    assert '<div class="row-form open" id="grant-new">' in page
    assert '<div class="grant-line">' not in page.split("<template", 1)[0]


def test_add_a_grant_brings_a_further_one_from_its_template(
    ui: TestClient, services: Services
) -> None:
    """With the script each click adds a grant from the template, its
    fields numbered on and a bin of its own. Without it the empty grant
    shows as before."""
    bot = services.users.create_user(ADMIN, "bot", [], [])
    page = ui.get(f"/ui/users/{bot.id}").text
    add = page.split("data-grant-add", 1)[0].rsplit("<button", 1)[1]
    assert "data-toggle" not in add
    template = page.split("<template data-grant-template>", 1)[1].split("</template>")[
        0
    ]
    assert 'name="g__i___allow" value="mail.read"' in template
    assert 'id="f-g__i___max"' in template
    assert "data-grant-drop" in template
    assert 'name="grants" value="1"' in page


# --- the batch of the users list ------------------------------------------------------


def test_ticked_users_are_disabled_and_enabled(
    ui: TestClient, services: Services
) -> None:
    one = services.users.create_user(ADMIN, "one", [], [])
    two = services.users.create_user(ADMIN, "two", [], [])
    page = ui.get("/ui/users").text
    assert 'id="users-batch"' in page and f'value="{one.id}" form="users-batch"' in page
    assert (
        'data-confirm="Apply to the ticked users?" data-confirm-label="Apply"' in page
    )
    done = post(ui, "/ui/users/batch", {"user": [one.id, two.id], "action": "disable"})
    assert "2 users disabled." in done.text
    assert all(services.users.get_user(ADMIN, u.id).disabled for u in (one, two))
    post(ui, "/ui/users/batch", {"user": [one.id], "action": "enable"})
    assert not services.users.get_user(ADMIN, one.id).disabled


def test_a_role_is_given_and_taken_and_the_caller_never_disabled(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "readers", [READER])
    one = services.users.create_user(ADMIN, "one", [], [])
    me = services.auth.user_named("admin")
    assert me is not None
    page = ui.get("/ui/users").text
    assert 'data-show-for="f-users-action:give_role take_role"' in page
    given = post(
        ui,
        "/ui/users/batch",
        {"user": [one.id], "action": "give_role", "role": "readers"},
    )
    assert "The role readers given to 1 user." in given.text
    assert services.users.get_user(ADMIN, one.id).roles == ["readers"]
    taken = post(
        ui,
        "/ui/users/batch",
        {"user": [one.id], "action": "take_role", "role": "readers"},
    )
    assert "The role readers taken from 1 user." in taken.text
    assert services.users.get_user(ADMIN, one.id).roles == []
    mixed = post(ui, "/ui/users/batch", {"user": [one.id, me.id], "action": "disable"})
    assert "Nothing changed. admin: A user cannot disable itself." in mixed.text
    assert not services.users.get_user(ADMIN, me.id).disabled
    # All or nothing: the one the caller may disable stays enabled too.
    assert not services.users.get_user(ADMIN, one.id).disabled


def test_a_user_deleted_meanwhile_is_not_named_by_its_id(
    ui: TestClient, services: Services
) -> None:
    one = services.users.create_user(ADMIN, "one", [], [])
    fields = {"user": [one.id, "usr_gone"], "action": "disable"}
    page = post(ui, "/ui/users/batch", fields).text
    assert "Nothing changed. One of the ticked users does not exist, or no" in page
    assert "usr_gone" not in page
    assert not services.users.get_user(ADMIN, one.id).disabled


def test_a_batch_needs_ticks_and_a_role_where_it_gives_one(ui: TestClient) -> None:
    unsaid = post(ui, "/ui/users/batch", {"user": ["usr_x"]})
    assert "Choose what to do with the ticked users." in unsaid.text
    nothing = post(ui, "/ui/users/batch", {"action": "disable"})
    assert "Tick at least one user." in nothing.text
    roleless = post(ui, "/ui/users/batch", {"user": ["usr_x"], "action": "give_role"})
    assert "Choose a role" in roleless.text


def test_a_reader_has_no_batch(app_client: TestClient, services: Services) -> None:
    services.users.create_user(ADMIN, "one", [], [])
    sign_in(app_client, *browser_user(services, service=["users.read"]))
    page = app_client.get("/ui/users").text
    assert 'id="users-batch"' not in page and 'form="users-batch"' not in page


def test_a_fold_says_what_it_holds(ui: TestClient, services: Services) -> None:
    """The Grants of a user's page stand open with their count, a fold of
    limits names those set, and single rights stand under the rights,
    out of the limits."""
    until = Grant(
        accounts=["*"],
        allow=["mail.read", "get_status"],
        folders=["inbox"],
        recipients=["*@example.org"],
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    user = services.users.create_user(ADMIN, "anna", [], [until], service=["audit"])
    page = ui.get(f"/ui/users/{user.id}").text
    assert '<details class="fold" open>\n      <summary>Grants · 1</summary>' in page
    assert "<summary>Service rights · 1</summary>" in page
    summary = re.search(r"<summary>(Limits · [^<]*)</summary>", page)
    assert summary is not None
    assert summary.group(1).startswith("Limits · folders, until ")
    assert summary.group(1).endswith(", send only to")
    fold = page.split("<summary>Limits", 1)[1].split("</details>", 1)[0]
    assert 'name="g0_more"' not in fold
    assert page.index('name="g0_allow"') < page.index('name="g0_more"')


def test_what_a_right_gives_stands_beside_its_tick(ui: TestClient) -> None:
    """Every group of rights has its plain words, on an account and of the
    service, beside its tick, the operations kept as the tooltip."""
    assert set(RIGHTS_ON_AN_ACCOUNT) == set(GROUP_NAMES)
    assert set(RIGHTS_OF_THE_SERVICE) == set(SERVICE_NAMES)
    page = ui.get("/ui/users/new").text
    assert (
        '<input type="checkbox" name="g0_allow" value="mail.read" /> mail.read '
        '<span class="right-words">read mail, folders, threads and attachments</span>'
    ) in page
    assert (
        '<input type="checkbox" name="service" value="audit" /> audit '
        '<span class="right-words">read the audit of administration</span>'
    ) in page
    # mail.write moves mail to the trash as well, which its words say.
    assert (
        'value="mail.write" /> mail.write <span class="right-words">mark, flag '
        "and move mail, also to the trash, make and rename folders</span>"
    ) in page
    assert page.count('<div class="checks rights"') >= 3
    assert 'title="list_accounts, get_account, get_status' in page


def test_folders_and_recipients_of_a_grant_are_lists(
    ui: TestClient, services: Services
) -> None:
    made = post(
        ui,
        "/ui/users",
        {
            "name": "clerk",
            "grants": "1",
            "g0_accounts": "*",
            "g0_allow": ["mail.read", "send"],
            "g0_folders": ["inbox", " Invoices 2026 ", ""],
            "g0_recipients": ["name@example.org", "*@example.org"],
        },
    )
    assert "clerk created" in made.text
    user = services.auth.user_named("clerk")
    assert user is not None
    assert user.grants[0].folders == ["inbox", "Invoices 2026"]
    assert user.grants[0].recipients == ["name@example.org", "*@example.org"]
    page = ui.get(f"/ui/users/{user.id}").text
    assert "<textarea" not in page
    rows = page.split('name="g0_recipients"')[0].split("data-list-rows")[1:]
    assert 'name="g0_folders" value="Invoices 2026" aria-label="Folder"' in rows[0]
    assert 'name="g0_recipients" value="*@example.org"' in page
    assert 'placeholder="New recipient"' in page
