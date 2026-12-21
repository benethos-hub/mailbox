"""A user's addresses to fetch a file from, on the user's page: a form
of their own, apart from name, roles and rights, saved after the own
password of whoever changes them, and a code with a second factor."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings

from ...conftest import ADMIN, UI_PASSWORD, browser_admin, browser_user
from ...ui_helpers import post, sign_in, signed_in, try_sign_in
from .factor_page_helpers import code_after, code_form, with_factor

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"


def _page(user_id: str) -> str:
    return f"/ui/users/{user_id}/attach-urls"


def test_the_form_of_name_and_rights_no_longer_holds_the_list(
    services: Services,
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    page = browser.get(f"/ui/users/{user.id}").text
    assert "attach_urls_shown" not in page
    # The field stands in the dialog of its own form alone.
    assert page.count('name="attach_urls"') == 1
    assert f'action="{_page(user.id)}"' in page
    # The big form saves without a password and leaves the list.
    saved = post(
        browser,
        f"/ui/users/{user.id}",
        {"name": "renamed", "attach_urls_shown": "1", "attach_urls": SHARED},
    )
    assert "Saved." in saved.text
    changed = services.users.get_user(ADMIN, user.id)
    assert (changed.name, changed.attach_urls) == ("renamed", [])


def test_an_administrator_saves_the_list_with_its_own_password(
    services: Services,
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    saved = post(
        browser,
        _page(user.id),
        {"attach_urls": f"{SHARED}\n\n{LOCAL}\n", "password": UI_PASSWORD},
    )
    assert "Addresses saved. 2 kept." in saved.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED, LOCAL]
    page = browser.get(f"/ui/users/{user.id}").text
    assert f'<span class="mono">{LOCAL}</span>' in page
    newest = services.audit.list_activity(ADMIN, limit=1).items[0]
    assert "attach_urls" in newest.model_dump_json()
    assert newest.user_id != user.id


@pytest.mark.parametrize("password", ["", "not the password"])
def test_a_wrong_or_missing_password_saves_nothing(
    services: Services, password: str
) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    refused = post(
        browser, _page(user.id), {"attach_urls": SHARED, "password": password}
    )
    assert "the password is not right" in refused.text
    assert 'id="change-urls"' in refused.text and "data-open" in refused.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == []


def test_a_refused_address_names_the_rule(services: Services) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    refused = post(
        browser,
        _page(user.id),
        {"attach_urls": "http://files.example.org/hidden/", "password": UI_PASSWORD},
    )
    assert "http only for 127.0.0.1" in refused.text
    assert "files.example.org/hidden" not in refused.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == []


def test_a_reader_of_users_sees_the_list_and_cannot_change_it(
    services: Services,
) -> None:
    client = TestClient(create_app(Settings(storage="memory"), services))
    sign_in(client, *browser_user(services, service=["users.read"]))
    user = services.users.create_user(ADMIN, "files", [], [])
    page = client.get(f"/ui/users/{user.id}").text
    assert "Addresses to fetch files from" in page
    assert 'name="attach_urls"' not in page
    sent = post(
        client, _page(user.id), {"attach_urls": SHARED, "password": UI_PASSWORD}
    )
    assert sent.status_code == 403
    assert services.users.get_user(ADMIN, user.id).attach_urls == []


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
    assert 'name="code"' in browser.get(f"/ui/users/{user.id}").text
    form = {"attach_urls": SHARED, "password": password}
    refused = post(browser, _page(user.id), form)
    assert "the code is not right" in refused.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == []
    saved = post(browser, _page(user.id), {**form, "code": code_after(secret)})
    assert "Addresses saved. 1 kept." in saved.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED]
