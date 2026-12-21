"""The sign-in page says why it shows: a session that ended."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.web.pages.session import COOKIE

from ...conftest import browser_user
from ...ui_helpers import post, sign_in

ENDED = '<div class="notice" role="status">Your session ended. Sign in again.</div>'


def test_a_session_that_ended_is_named_on_the_sign_in_page(
    app_client: TestClient, services: Services
) -> None:
    name, password = browser_user(services, service=["users.read"])
    sign_in(app_client, name, password)
    assert app_client.get("/ui/users").status_code == 200
    # The password changed in another browser: the session here ends.
    user = services.auth.user_named(name)
    assert user is not None
    asyncio.run(
        services.auth.passwords.set(
            user.id, name, "another long passphrase", must_change=False
        )
    )
    answer = app_client.get("/ui/users", follow_redirects=False)
    assert answer.headers["location"] == "/ui/login?next=/ui/users&notice=ended"
    # The browser forgets the session, so the sign-in page says it once.
    assert f'{COOKIE}=""' in answer.headers["set-cookie"]
    assert ENDED in app_client.get(answer.headers["location"]).text
    assert ENDED not in app_client.get("/ui/users").text


def test_a_browser_without_a_session_is_not_told_one_ended(
    app_client: TestClient,
) -> None:
    answer = app_client.get("/ui/users", follow_redirects=False)
    assert answer.headers["location"] == "/ui/login?next=/ui/users"
    assert ENDED not in app_client.get("/ui/users").text


def test_a_sign_out_says_signed_out_not_ended(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_user(services, service=["users.read"]))
    page = post(app_client, "/ui/logout").text
    assert "Signed out." in page and ENDED not in page
    assert ENDED not in app_client.get("/ui").text
