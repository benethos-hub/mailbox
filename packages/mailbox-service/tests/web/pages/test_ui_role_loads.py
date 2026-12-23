"""A role loaded into the rights of a user's form (PERMISSIONS.md 8.7):
rows added without accounts, what was typed kept, nothing stored."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.common.clock import utc_now
from benethos_mailbox_service.data.models import Grant

from ...conftest import ADMIN, bearer_for, browser_user
from ...ui_helpers import post, sign_in

LOADED = "The role {} is loaded: its grants are added below"


def _sender(services: Services) -> None:
    """A role that reads in a folder and sends a few a day to anyone, with
    an end, and a right of the service."""
    services.roles.create_role(
        ADMIN,
        "sender",
        [
            Grant(
                accounts=["*"],
                allow=["mail.read", "send", "get_status"],
                max_sends_per_day=5,
                folders=["inbox"],
                expires_at=utc_now() + timedelta(days=30),
            )
        ],
        ["webhooks.manage", "list_users"],
    )


def _import_of(page: str) -> str:
    """The import of a role in the tools of the grant editor."""
    tools = page.split('<div class="grant-tools">', 1)[1].split("</div>", 1)[0]
    assert 'id="f-load" name="load"' in tools
    return tools


def test_both_pages_of_a_user_offer_every_role_to_load(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    services.roles.create_role(
        ADMIN, "readers", [Grant(accounts=["*"], allow=["mail.read"])]
    )
    anna = services.users.create_user(ADMIN, "anna", [], [])
    for url, action in (
        ("/ui/users/new", "/ui/users/new/load"),
        (f"/ui/users/{anna.id}", f"/ui/users/{anna.id}/load"),
    ):
        page = ui.get(url).text
        tools = _import_of(page)
        for role in ("readers", "tpl"):
            assert f'<option value="{role}">{role}</option>' in tools
        assert f'formaction="{action}" formnovalidate>' in tools
        assert "Import</button>" in tools
        # A ticked role and an imported one are told apart under Roles.
        assert "A ticked role is held" in page


def test_a_load_on_a_new_user_adds_rows_and_keeps_what_was_typed(
    ui: TestClient, services: Services, account_id: str
) -> None:
    _sender(services)
    page = post(
        ui,
        "/ui/users/new/load",
        {
            "name": "anna",
            "signs_in_to": "ui",
            "grants": "2",
            "g0_accounts": account_id,
            "g0_allow": "drafts",
            "service": "audit",
            "load": "sender",
        },
    )
    assert page.status_code == 200
    assert LOADED.format("sender") in page.text
    assert 'value="anna"' in page.text
    assert 'name="signs_in_to" value="ui" checked' in page.text
    # The row typed first, the loaded one second, then the empty one.
    assert 'name="grants" value="3"' in page.text
    assert 'name="g0_accounts" value="' + account_id + '" checked' in page.text
    assert 'name="g1_loaded" value="sender"' in page.text
    assert 'name="g1_allow" value="send" checked' in page.text
    # The first row of the import takes the cursor, the name gives it up.
    assert 'name="g1_accounts" value="*" autofocus />' in page.text
    assert 'id="f-name" name="name" value="anna" required placeholder' in page.text
    # The row holds folders, so the page asks to check them.
    assert "Check its folders too" in page.text
    assert 'id="f-g1_max" name="g1_max" inputmode="numeric" value="5"' in page.text
    assert 'name="g1_folders" value="inbox"' in page.text
    assert 'name="g1_expires" type="datetime-local" value=""' in page.text
    assert 'name="g1_more" value="get_status"' in page.text
    for right in ("audit", "webhooks.manage"):
        assert f'name="service" value="{right}" checked' in page.text
    assert 'name="service_more" value="list_users"' in page.text
    assert all(u.name != "anna" for u in services.users.list_users(ADMIN))


def test_a_load_on_a_user_page_keeps_its_rows_and_stores_nothing(
    ui: TestClient, services: Services, account_id: str
) -> None:
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    own = Grant(accounts=[account_id], allow=["mail.read"])
    anna = services.users.create_user(ADMIN, "anna", [], [own])
    page = post(
        ui,
        f"/ui/users/{anna.id}/load",
        {
            "grants": "2",
            "g0_accounts": account_id,
            "g0_allow": "mail.read",
            "load": "tpl",
        },
    )
    assert LOADED.format("tpl") in page.text
    assert '<span class="tag">from the role tpl</span>' in page.text
    assert "From the role tpl: choose its accounts." in page.text
    # The role holds no folders, so nothing asks to check them.
    assert "Check its folders too" not in page.text
    stored = services.users.get_user(ADMIN, anna.id)
    assert stored.name == "anna" and stored.grants == [own]


def test_a_loaded_grant_is_saved_once_its_accounts_are_chosen(
    ui: TestClient, services: Services, account_id: str
) -> None:
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    anna = services.users.create_user(ADMIN, "anna", [], [])
    row = {"name": "anna", "grants": "1", "g0_allow": "drafts", "g0_loaded": "tpl"}
    refused = post(ui, f"/ui/users/{anna.id}", row)
    assert "Each grant needs its accounts" in refused.text
    assert 'name="g0_loaded" value="tpl"' in refused.text
    saved = post(ui, f"/ui/users/{anna.id}", {**row, "g0_accounts": account_id})
    assert "Saved." in saved.text
    assert services.users.get_user(ADMIN, anna.id).grants == [
        Grant(accounts=[account_id], allow=["drafts"])
    ]


def test_a_loaded_grant_that_sends_names_its_recipients(
    ui: TestClient, services: Services, account_id: str
) -> None:
    row = {
        "name": "anna",
        "grants": "1",
        "g0_accounts": account_id,
        "g0_allow": "send",
        "g0_loaded": "sender",
    }
    refused = post(ui, "/ui/users", row)
    assert "Grant 1 may send: name the addresses in Send only to." in refused.text
    # A single right that sends as well.
    for right in ("send_message", "send_draft"):
        single = {**row, "g0_allow": "mail.read", "g0_more": right}
        refused = post(ui, "/ui/users", single)
        assert "Grant 1 may send: name the addresses" in refused.text, right
    made = post(ui, "/ui/users", {**row, "g0_recipients": "*@example.org"})
    assert "anna created." in made.text
    # Typed by hand, a grant that sends to anyone is the caller's choice.
    by_hand = {k: v for k, v in row.items() if k != "g0_loaded"}
    assert "bob created." in post(ui, "/ui/users", {**by_hand, "name": "bob"}).text


def test_a_load_asks_to_read_the_role(
    app_client: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    sign_in(app_client, *browser_user(services, service=["create_user", "list_users"]))
    page = post(app_client, "/ui/users/new/load", {"name": "x", "load": "tpl"})
    assert "It needs the right to get role." in page.text
    assert LOADED.format("tpl") not in page.text
    # A token of the API opens no page: without a session to the sign-in.
    headers = bearer_for(services, service=["admin"])
    app_client.cookies.clear()
    answer = app_client.post(
        "/ui/users/new/load", headers=headers, follow_redirects=False
    )
    assert answer.status_code == 303
    assert answer.headers["location"].startswith("/ui/login")


# --- New role starts from a role -------------------------------------------------


def test_new_role_offers_the_roles_beside_its_four_templates(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(
        ADMIN, "readers", [Grant(accounts=["*"], allow=["mail.read"])]
    )
    page = ui.get("/ui/roles/new").text
    for template in ("reader", "agent", "sender", "operator"):
        assert f'name="fill" value="{template}"' in page
    tools = _import_of(page)
    assert '<option value="readers">readers</option>' in tools
    assert 'formaction="/ui/roles/new/load" formnovalidate>' in tools
    assert "Nothing is stored before Create." in page
    # The roles are offered inside the form, right of Add a grant, so an
    # import sends what was typed.
    assert page.index('action="/ui/roles"') < page.index('class="role-import"')
    assert page.index("Add a grant") < page.index('class="role-import"')


def test_start_from_on_new_role_holds_the_four_alone(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(
        ADMIN, "readers", [Grant(accounts=["*"], allow=["mail.read"])]
    )
    page = ui.get("/ui/roles/new?template=reader").text
    card = page.split("<h2>Start from</h2>", 1)[1].split("</section>", 1)[0]
    actions = re.findall(
        r'<li>(?:<span>)?<button class="link"[^>]*formaction="([^"]+)"', card
    )
    assert actions == [*(["/ui/roles/new/fill"] * 4), "/ui/roles/new/empty"]
    filled = re.findall(r'name="fill" value="(\w+)"', card)
    assert filled == ["reader", "agent", "sender", "operator"]
    # A stored role is imported under Grants, not started from here.
    assert "readers" not in card and 'name="load"' not in card


def test_a_load_on_new_role_keeps_the_typed_id_and_creates_a_template(
    ui: TestClient, services: Services
) -> None:
    _sender(services)
    page = post(
        ui,
        "/ui/roles/new/load",
        {"id": "helper", "grants": "1", "load": "sender"},
    )
    assert LOADED.format("sender") in page.text
    assert "or none for a template" in page.text
    assert 'name="id" value="helper"' in page.text
    assert 'name="g0_loaded" value="sender"' in page.text
    assert "choose its accounts, or none for a template." in page.text
    assert [r.id for r in services.roles.list_roles(ADMIN)] == ["sender"]
    row = {
        "id": "helper",
        "grants": "1",
        "g0_allow": ["mail.read", "send"],
        "g0_loaded": "sender",
    }
    refused = post(ui, "/ui/roles", row)
    assert "Grant 1 may send: name the addresses in Send only to." in refused.text
    made = post(ui, "/ui/roles", {**row, "g0_recipients": "*@example.org"})
    assert "Role helper created." in made.text
    [grant] = services.roles.get_role(ADMIN, "helper").grants
    assert grant.accounts == [] and grant.recipients == ["*@example.org"]


def test_a_load_on_new_role_asks_to_create_a_role(
    app_client: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    sign_in(app_client, *browser_user(services, service=["list_roles", "get_role"]))
    page = post(app_client, "/ui/roles/new/load", {"id": "x", "load": "tpl"})
    assert page.status_code == 403
    assert LOADED.format("tpl") not in page.text


# --- Enter means the form's own button --------------------------------------------


def _first_submit(page: str, action: str) -> str:
    """The first submit button of the form posted to ``action``."""
    form = page.split(f'action="{action}"', 1)[1]
    start = form.index('type="submit"')
    return form[form.rindex("<button", 0, start) : form.index("</button>", start)]


def test_the_first_button_of_a_form_with_imports_is_its_own(
    ui: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    anna = services.users.create_user(ADMIN, "anna", [], [])
    for url, action, label in (
        ("/ui/users/new", "/ui/users", "Create"),
        (f"/ui/users/{anna.id}", f"/ui/users/{anna.id}", "Save"),
        ("/ui/roles/new", "/ui/roles", "Create"),
    ):
        first = _first_submit(ui.get(url).text, action)
        assert 'class="sr"' in first and 'tabindex="-1"' in first, url
        assert "formaction" not in first and first.endswith(f">{label}"), url


# --- A template of the code adds as an import does ---------------------------------


def test_a_template_adds_its_grant_and_keeps_what_was_typed(
    ui: TestClient, account_id: str
) -> None:
    page = post(
        ui,
        "/ui/roles/new/fill",
        {
            "id": "helpers",
            "grants": "2",
            "g0_accounts": account_id,
            "g0_allow": "drafts",
            "fill": "operator",
        },
    )
    assert page.status_code == 200
    assert "The template Operator is added" in page.text
    assert 'name="id" value="helpers"' in page.text
    assert f'name="g0_accounts" value="{account_id}" checked' in page.text
    # The template's grant follows, with its accounts, marked by no role.
    assert 'name="g1_accounts" value="*" checked autofocus' in page.text
    assert 'name="g1_allow" value="accounts.manage" checked' in page.text
    assert 'name="g1_loaded"' not in page.text
    assert 'name="service" value="webhooks.manage" checked' in page.text
    assert 'name="template" value="operator"' in page.text


def test_a_template_takes_the_name_only_where_none_was_typed(ui: TestClient) -> None:
    page = post(ui, "/ui/roles/new/fill", {"id": "", "grants": "1", "fill": "agent"})
    assert 'name="id" value="agent"' in page.text


def test_the_sender_rule_stays_when_another_template_is_added(
    ui: TestClient,
) -> None:
    page = post(
        ui,
        "/ui/roles/new/fill",
        {"id": "x", "grants": "1", "template": "sender", "fill": "reader"},
    )
    assert 'name="template" value="sender"' in page.text


def test_empty_form_asks_while_something_was_typed(ui: TestClient) -> None:
    page = ui.get("/ui/roles/new").text
    empty = page.split('formaction="/ui/roles/new/empty"', 1)[1].split(">", 1)[0]
    assert 'data-confirm="Drop what was typed' in empty
    assert 'data-confirm-when="edited"' in empty
    dropped = post(ui, "/ui/roles/new/empty", {"id": "x"}, follow_redirects=False)
    assert dropped.status_code == 303
    assert dropped.headers["location"] == "/ui/roles/new"


@pytest.mark.parametrize("where", ["users/new", "roles/new", "user"])
def test_a_role_that_is_gone_leaves_the_form_as_it_was_typed(
    ui: TestClient, services: Services, account_id: str, where: str
) -> None:
    if where == "user":
        where = f"users/{services.users.create_user(ADMIN, 'anna', [], []).id}"
    page = post(
        ui,
        f"/ui/{where}/load",
        {
            "id": "helpers",
            "name": "typed name",
            "grants": "2",
            "g0_accounts": account_id,
            "g0_allow": "drafts",
            "load": "gone",
        },
    )
    assert page.status_code == 400
    assert "This role does not exist, or no longer." in page.text
    assert f'name="g0_accounts" value="{account_id}" checked' in page.text
    assert 'name="g0_allow" value="drafts" checked' in page.text
    if where == "users/new":
        assert 'value="typed name"' in page.text
    if where == "roles/new":
        assert 'name="id" value="helpers"' in page.text
