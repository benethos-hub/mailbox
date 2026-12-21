"""The overview of a new installation offers the next step: the first
account for whoever may connect one, a token for whoever has none, and
the state of the second factor with its page."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import ADMIN, browser_user
from ...ui_helpers import sign_in


def _card(page: str, title: str) -> str:
    return page.split(f"<h2>{title}</h2>", 1)[1].split("</section>", 1)[0]


def test_an_admin_is_offered_the_first_account_and_a_token(
    ui: TestClient,
) -> None:
    page = ui.get("/ui").text
    accounts = _card(page, "Your accounts")
    assert "No account you may use yet." in accounts
    assert 'href="/ui/accounts/new"' in accounts and "Connect an account" in accounts
    you = _card(page, "You")
    assert '<a href="/ui/second-factor">Set one up</a>' in you
    assert '?tab=access">Make one on your page</a>' in you


def test_a_user_without_rights_is_told_who_gives_them(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_user(services))
    page = app_client.get("/ui").text
    accounts = _card(page, "Your accounts")
    assert "An administrator gives you rights on one." in accounts
    assert "/ui/accounts/new" not in accounts
    you = _card(page, "You")
    assert "Set one up" in you
    # Who may not see its tokens is not told of them.
    assert "Tokens" not in you


def test_a_user_who_may_not_make_a_token_is_told_who_does(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_user(services, service=["list_tokens"]))
    you = _card(app_client.get("/ui").text, "You")
    assert "an administrator makes one for you" in you


def test_a_user_with_a_token_is_not_asked_for_one(
    ui: TestClient, services: Services
) -> None:
    [admin] = [u for u in services.users.list_users(ADMIN) if u.name == "admin"]
    services.auth.issue_token(admin.id, "tests")
    assert "Tokens" not in _card(ui.get("/ui").text, "You")
