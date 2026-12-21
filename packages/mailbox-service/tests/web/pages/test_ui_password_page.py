"""The Password page: the field of a password set by someone else named
for what it is, the way elsewhere refused with a sentence, the rule
under the new field, Show beside the two new ones and a repeat the
browser checks (docs/mailbox-service/ui/pages.md 4.7)."""

from __future__ import annotations

import asyncio
import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import browser_user
from ...ui_helpers import sign_in, try_sign_in

SET_FOR_YOU = "a password set for this user"
OWN_PASSWORD_FIRST = "Choose a password of your own first."


def _owes_a_change(app_client: TestClient, services: Services) -> None:
    """A user whose password was set by someone else, signed in."""
    name, _ = browser_user(services, service=["users.read"])
    user = services.auth.user_named(name)
    assert user is not None
    asyncio.run(
        services.auth.passwords.set(user.id, name, SET_FOR_YOU, must_change=True)
    )
    landed = try_sign_in(app_client, name, SET_FOR_YOU)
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
    assert _label(page, "f-current") == "One-time password"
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
    assert _label(page, "f-current") == "Current password"
    assert "The one you signed in with." not in page
    assert '<span class="hint" id="h-new">At least 15 characters.</span>' in page
    assert re.search(r'id="f-repeat"[^>]*data-same-as="f-new"', page)
    shows = re.findall(r'<button[^>]*data-reveal="([\w-]+)"[^>]*>Show</button>', page)
    assert shows == ["f-new", "f-repeat"]
    assert OWN_PASSWORD_FIRST not in page
