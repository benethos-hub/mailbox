"""The Password page: the field of a password set by someone else named
for what it is, the way elsewhere refused with a sentence, the rule
under the new field, an eye beside each password and a repeat the
browser checks (docs/mailbox-service/ui/pages.md 4.7)."""

from __future__ import annotations

import asyncio
import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import browser_user
from ...ui_helpers import post, sign_in, try_sign_in

SET_FOR_YOU = "a password set for this user"
OWN_PASSWORD_FIRST = "Choose a password of your own first."


def _owes_a_change(
    app_client: TestClient, services: Services, next: str = "/ui"
) -> None:
    """A user whose password was set by someone else, signed in, asking
    for ``next``."""
    name, _ = browser_user(services, service=["users.read"])
    user = services.auth.user_named(name)
    assert user is not None
    asyncio.run(
        services.auth.passwords.set(user.id, name, SET_FOR_YOU, must_change=True)
    )
    landed = try_sign_in(app_client, name, SET_FOR_YOU, next=next)
    assert landed.headers["location"] == "/ui/password"


def _label(page: str, field: str) -> str:
    found = re.search(rf'<label for="{field}">([^<]*)</label>', page)
    assert found, f"no label of {field}"
    return found[1]


def test_a_password_set_by_someone_else_is_named_so(
    app_client: TestClient, services: Services
) -> None:
    _owes_a_change(app_client, services)
    page = app_client.get("/ui/password").text
    assert _label(page, PROOF) == "One-time password"
    assert "The one you signed in with." in page


def test_a_page_asked_for_meanwhile_says_why_it_is_not_shown(
    app_client: TestClient, services: Services
) -> None:
    _owes_a_change(app_client, services)
    # A part that reloads itself goes there without a word.
    part = app_client.get("/ui/users", headers={"X-Mailbox-Reload": "1"})
    assert part.status_code in (200, 204, 303)
    assert OWN_PASSWORD_FIRST not in app_client.get("/ui/password").text
    page = app_client.get("/ui/users").text
    assert OWN_PASSWORD_FIRST in page
    # Said once.
    assert OWN_PASSWORD_FIRST not in app_client.get("/ui/password").text


def test_the_page_of_a_password_of_ones_own(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_user(services, service=["users.read"]))
    page = app_client.get("/ui/password").text
    assert _label(page, PROOF) == "Your password"
    assert "The one you signed in with." not in page
    assert '<span class="hint" id="h-new">At least 15 characters.</span>' in page
    assert re.search(r'id="f-repeat"[^>]*data-same-as="f-new"', page)
    shows = re.findall(r'<button class="icon-btn"[^>]*data-reveal="([\w-]+)"', page)
    assert shows == ["f-new", "f-repeat", PROOF]
    assert OWN_PASSWORD_FIRST not in page
    # The card holds the new password twice, its button opens the dialog,
    # which asks the proof and sends the form with a button of the same word.
    card, dialog = page.split('<dialog class="ask form-dialog" id="change-password"')
    assert 'name="current_password"' not in card
    opener = r'<button class="primary" type="button" data-dialog="change-password">'
    assert re.search(opener + r".*Change password</button>", card)
    assert "Your password confirms it is you." in dialog
    assert f'id="{PROOF}" name="current_password"' in dialog
    assert re.search(
        r'<button class="primary" type="submit">.*Change password</button>', dialog
    )


NEW_PASSWORD = "a passphrase of my very own"
# The field of the proof in the dialog of Change password.
PROOF = "f-change-password-password"


def _change(app_client: TestClient) -> str:
    """The owed change sent, where it leads."""
    answer = post(
        app_client,
        "/ui/password",
        {
            "current_password": SET_FOR_YOU,
            "new_password": NEW_PASSWORD,
            "repeat_password": NEW_PASSWORD,
        },
        follow_redirects=False,
    )
    assert answer.status_code == 303, answer.text
    return answer.headers["location"]


def test_the_page_asked_for_survives_the_change(
    app_client: TestClient, services: Services
) -> None:
    asked = "/ui/connect/consent?consent_challenge=abc"
    _owes_a_change(app_client, services, next=asked)
    assert _change(app_client) == asked


def test_without_a_page_asked_for_the_change_leads_to_the_overview(
    app_client: TestClient, services: Services
) -> None:
    _owes_a_change(app_client, services)
    assert _change(app_client) == "/ui"
