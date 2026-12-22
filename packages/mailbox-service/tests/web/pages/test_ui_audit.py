"""The audit of administration in the configuration UI: its page under
Service and the card on a user's page, for ``audit`` in ``service``."""

from __future__ import annotations

import asyncio
import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.activity import Actor
from benethos_mailbox_service.domain.activity import auth as said

from ...conftest import ADMIN, browser_admin, browser_user
from ...ui_helpers import sign_in

READER = Grant(accounts=["*"], allow=["mail.read"])


def test_the_page_lists_who_did_what(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna <b>", [], [READER])
    assert 'href="/ui/audit"' in app_client.get("/ui").text
    page = app_client.get("/ui/audit").text
    assert 'href="/ui/audit" class="active"' in page
    assert "Kept 90 days" in page
    # Its own sign-in, through the UI.
    assert "auth.signed_in" in page
    assert "the UI" in page
    # A name is text, never markup.
    assert "Anna &lt;b&gt;" in page
    assert "Anna <b>" not in page
    assert f'href="/ui/audit?record={anna.id}"' in page
    assert 'class="tag ok">done' in page


def test_a_sign_in_with_a_second_factor_is_none_with_a_token(
    app_client: TestClient, services: Services
) -> None:
    """A row says how its user came: with a code or a recovery code
    beside the password it is the UI still, never a token."""
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    for credential in ("password+totp", "password+recovery", "password+passkey"):
        by = Actor.signed_in(anna.name, anna.id, "192.0.2.7", credential)
        services.activity.record(said.UiSignIn(by=by))
    page = app_client.get("/ui/audit").text
    assert "the UI, with a code from 192.0.2.7" in page
    assert "the UI, with a recovery code from 192.0.2.7" in page
    assert "the UI, with a passkey from 192.0.2.7" in page
    assert "token <span" not in page


def test_a_connected_app_is_named_as_one(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    by = Actor("Anna", anna.id, "An app", "192.0.2.7", "connect:app-1")
    services.activity.record(said.ConfirmFailed(by=by))
    # Hydra's ids of a registered app are UUIDs: shown whole.
    long_id = "0f8e2a9c-3b1d-4c55-9e7a-6d2b1c0a9f31"
    by = Actor("Anna", anna.id, "An app", "192.0.2.8", "connect:" + long_id)
    services.activity.record(said.ConfirmFailed(by=by))
    page = app_client.get("/ui/audit").text
    assert 'the app <span class="mono">app-1</span> from 192.0.2.7' in page
    assert f'the app <span class="mono">{long_id}</span> from 192.0.2.8' in page
    assert "token <span" not in page


def test_the_filter_bar_narrows_the_list(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    services.roles.create_role(ADMIN, "readers", [READER])

    def rows(**params: str) -> set[str]:
        page = app_client.get("/ui/audit", params=params).text
        return set(re.findall(r'<span class="mono">(\w+\.\w+)</span>', page))

    assert rows(activity="users.role_created") == {"users.role_created"}
    assert rows(activity="users") == {"users.created", "users.role_created"}
    assert rows(record=anna.id) == {"users.created"}
    # The admin of the test made both, the browser's user signed in.
    assert rows(user=ADMIN.user_id) == {"users.created", "users.role_created"}
    nothing = app_client.get("/ui/audit", params={"record": "usr_nobody"}).text
    assert "Nothing that matches." in nothing
    wrong = app_client.get("/ui/audit", params={"after": "not a day"})
    assert wrong.status_code == 200
    assert "Filter:" in wrong.text


def test_the_page_is_for_audit_in_service(
    app_client: TestClient, services: Services
) -> None:
    sign_in(
        app_client,
        *browser_user(
            services, Grant(accounts=["*"], allow=["audit"]), service=["users.manage"]
        ),
    )
    assert 'href="/ui/audit"' not in app_client.get("/ui").text
    assert app_client.get("/ui/audit").status_code == 403


def test_an_auditor_sees_the_page(app_client: TestClient, services: Services) -> None:
    sign_in(app_client, *browser_user(services, service=["audit"]))
    assert 'href="/ui/audit"' in app_client.get("/ui").text
    assert app_client.get("/ui/audit").status_code == 200


def test_the_card_on_a_users_page(app_client: TestClient, services: Services) -> None:
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER], service=["admin"])
    services.roles.create_role(services.auth.access_of(anna.id), "readers", [READER])
    page = app_client.get(f"/ui/users/{anna.id}?tab=activity").text
    assert "Recent activity" in page
    assert "users.role_created" in page
    # What was done to Anna is not what Anna did.
    assert "users.created" not in page
    assert f'href="/ui/audit?user={anna.id}"' in page
    assert f'href="/ui/audit?record={anna.id}"' in page


def test_no_card_without_the_right(app_client: TestClient, services: Services) -> None:
    sign_in(app_client, *browser_user(services, service=["users.read"]))
    anna = services.users.create_user(ADMIN, "Anna", [], [])
    page = app_client.get(f"/ui/users/{anna.id}")
    assert page.status_code == 200
    assert "Recent activity" not in page.text


def test_the_editor_offers_audit_in_both_lists(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    page = app_client.get("/ui/users/new").text
    assert 'name="service" value="audit"' in page
    assert 'name="g0_allow" value="audit"' in page
    assert 'title="list_activity"' in page
    assert 'title="list_sends, list_all_sends"' in page


def test_a_row_shows_no_whole_id_as_text(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    page = app_client.get("/ui/audit").text
    # The whole id stands only in attributes: a title and the link's query.
    assert anna.id in page
    assert anna.id not in re.sub(r'"[^"]*"', '""', page)
    assert 'title="Everything about this record"' in page
    assert '<span class="word">This record</span>' in page
    assert f'<span class="mono" title="{anna.id}">{anna.id[:12]}…</span>' in page
    narrowed = app_client.get("/ui/audit", params={"record": anna.id}).text
    assert '<span class="mono">users.created</span>' in narrowed
    assert '<span class="mono">auth.signed_in</span>' not in narrowed
    assert '<td class="date">' in page


def _row_of(page: str, activity: str) -> str:
    found = re.search(rf"<tr>(?:(?!</tr>).)*{re.escape(activity)}.*?</tr>", page, re.S)
    assert found, f"no row {activity}"
    return found[0]


def test_a_row_leads_to_its_record_while_it_exists(
    app_client: TestClient, services: Services
) -> None:
    """The sentence links to the page of the user or role it names, the
    way to everything about the record is an icon at the row's end, left
    out where the list is narrowed to that record."""
    sign_in(app_client, *browser_admin(services))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    gone = services.users.create_user(ADMIN, "Gone", [], [READER])
    asyncio.run(services.users.delete_user(ADMIN, gone.id))
    services.roles.create_role(ADMIN, "mail team", [READER])
    page = app_client.get("/ui/audit").text
    created = _row_of(page, f'title="{anna.id}"')
    assert f'<a href="/ui/users/{anna.id}">' in created
    assert f'href="/ui/audit?record={anna.id}"' in created
    assert 'href="/ui/roles/mail%20team"' in _row_of(page, "users.role_created")
    # A record that is gone has no page to lead to.
    assert f'href="/ui/users/{gone.id}"' not in page
    assert f'href="/ui/audit?record={gone.id}"' in page
    narrowed = app_client.get("/ui/audit", params={"record": anna.id}).text
    assert f'href="/ui/audit?record={anna.id}"' not in narrowed
    assert f'<a href="/ui/users/{anna.id}">' in narrowed


def test_a_record_the_reader_may_not_open_has_no_link(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_user(services, service=["audit"]))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    page = app_client.get("/ui/audit").text
    assert f'href="/ui/audit?record={anna.id}"' in page
    assert f'href="/ui/users/{anna.id}"' not in page
