"""A user's addresses to fetch a file from, on the user's page: a list
apart from the form of name, roles and rights, edited in the page and
saved once after the own password of whoever saves it, and a code with a
second factor. A list as it was asks nothing."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings

from ...conftest import ADMIN, UI_PASSWORD, browser_admin, browser_user
from ...ui_helpers import post, sign_in, signed_in, try_sign_in
from .factor_page_helpers import code_after, code_form, with_factor

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"
OTHER = "https://other.example.org/files/"


def _url(user_id: str) -> str:
    return f"/ui/users/{user_id}/attach-urls"


def _saved(browser: TestClient, user_id: str, urls: list[str], **proof: str) -> str:
    return post(browser, _url(user_id), {"attach_urls": urls, **proof}).text


def _kept(services: Services, user_id: str, urls: list[str]) -> None:
    user = services.repositories.users.get(user_id)
    services.repositories.users.save(user.model_copy(update={"attach_urls": urls}))


def _notice(page: str) -> str:
    found = re.search(r'<div class="notice err" role="alert">(.*?)</div>', page)
    assert found is not None
    return found.group(1)


def _field(entry: str) -> str:
    return f'name="attach_urls" value="{entry}"'


def test_the_form_of_the_rights_no_longer_holds_the_list(
    services: Services,
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [SHARED])
    page = browser.get(f"/ui/users/{user.id}?tab=settings").text
    # The list in a form of its own, a field per entry with its Remove.
    assert f'action="{_url(user.id)}"' in page
    assert _field(SHARED) in page and f'aria-label="Remove {SHARED}"' in page
    assert "data-list-new" in page
    # The big form and the card of the name save without a password and
    # leave the list.
    sent = {"attach_urls_shown": "1", "attach_urls": LOCAL}
    saved = post(browser, f"/ui/users/{user.id}", {**sent, "disabled": "1"})
    assert "Saved." in saved.text
    renamed = post(browser, f"/ui/users/{user.id}/about", {**sent, "name": "renamed"})
    assert "Saved." in renamed.text
    changed = services.users.get_user(ADMIN, user.id)
    assert (changed.name, changed.disabled) == ("renamed", True)
    assert changed.attach_urls == [SHARED]


def test_an_administrator_saves_several_changes_at_once_with_its_own_password(
    services: Services,
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [SHARED, LOCAL])
    saved = _saved(browser, user.id, ["", LOCAL, OTHER], password=UI_PASSWORD)
    assert "Addresses saved. 2 kept." in saved
    assert services.users.get_user(ADMIN, user.id).attach_urls == [LOCAL, OTHER]
    assert _field(OTHER) in browser.get(f"/ui/users/{user.id}?tab=settings").text
    newest = services.audit.list_activity(ADMIN, limit=1).items[0]
    assert "attach_urls" in newest.model_dump_json()
    assert newest.user_id != user.id


def test_a_list_as_it_was_asks_nothing_and_saves_nothing(
    services: Services,
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [SHARED])
    before = services.audit.list_activity(ADMIN, limit=1).items[0].id
    assert "Nothing changed." in _saved(browser, user.id, [SHARED, ""])
    assert services.audit.list_activity(ADMIN, limit=1).items[0].id == before


@pytest.mark.parametrize("password", ["", "not the password"])
def test_a_wrong_or_missing_password_saves_nothing_and_keeps_the_list_typed(
    services: Services, password: str
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [LOCAL])
    refused = post(
        browser, _url(user.id), {"attach_urls": [LOCAL, OTHER], "password": password}
    )
    assert refused.status_code == 400
    assert _notice(refused.text) == "Your password is not right."
    assert _field(LOCAL) in refused.text and _field(OTHER) in refused.text
    assert f"data-list-was='[\"{LOCAL}\"]'" in refused.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == [LOCAL]


def test_a_refused_address_names_the_rule(services: Services) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    hidden = "http://files.example.org/hidden/"
    refused = _saved(browser, user.id, [SHARED, hidden], password=UI_PASSWORD)
    notice = _notice(refused)
    assert "http only for 127.0.0.1" in notice and "files.example.org" not in notice
    assert services.users.get_user(ADMIN, user.id).attach_urls == []


def test_a_reader_of_users_sees_the_list_and_cannot_change_it(
    services: Services,
) -> None:
    client = TestClient(create_app(Settings(storage="memory"), services))
    sign_in(client, *browser_user(services, service=["users.read"]))
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [SHARED])
    page = client.get(f"/ui/users/{user.id}?tab=settings").text
    assert "Addresses to fetch files from" in page
    assert f'<span class="mono">{SHARED}</span>' in page
    assert 'name="attach_urls"' not in page
    sent = post(client, _url(user.id), {"attach_urls": [], "password": UI_PASSWORD})
    assert sent.status_code == 403
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED]


def test_an_administrator_with_a_second_factor_gives_a_code(
    master_key: None, services: Services
) -> None:
    services.vault.initialize()
    browser = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_admin(services)
    secret, codes = with_factor(services, name)
    try_sign_in(browser, name, password)
    code_form(browser, codes[0])
    user = services.users.create_user(ADMIN, "files", [], [])
    assert 'name="code"' in _saved(browser, user.id, [SHARED], step="review")
    refused = _saved(browser, user.id, [SHARED], password=password)
    assert "The code is not right" in refused
    assert services.users.get_user(ADMIN, user.id).attach_urls == []
    saved = _saved(
        browser, user.id, [SHARED], password=password, code=code_after(secret)
    )
    assert "Addresses saved. 1 kept." in saved
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED]
