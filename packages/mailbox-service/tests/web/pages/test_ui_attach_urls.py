"""The page of a user's own addresses to fetch a file from: for the
holder of set_own_attach_urls alone, only the caller's own list, and a
change after the password once more, and a code with a second factor."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST

from ...conftest import ADMIN, UI_PASSWORD, browser_user
from ...ui_helpers import csrf_of, post, sign_in, try_sign_in
from .factor_page_helpers import code_after, code_form, with_factor

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"
PAGE = "/ui/attach-urls"


def _browser(services: Services, *service: str) -> tuple[TestClient, str, str]:
    client = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_user(services, service=list(service))
    sign_in(client, name, password)
    [user] = [u for u in services.users.list_users(ADMIN) if u.name == name]
    return client, user.id, name


def _saved(client: TestClient, urls: str, **proof: str) -> str:
    answer = post(client, PAGE, {"attach_urls": urls, **proof})
    return answer.text


def _newest(services: Services) -> str:
    return services.audit.list_activity(ADMIN, limit=1).items[0].model_dump_json()


def test_the_holder_of_the_right_finds_the_page_in_the_menu(
    services: Services,
) -> None:
    client, _, _ = _browser(services, "attach.own")
    assert f'href="{PAGE}"' in client.get("/ui").text
    page = client.get(PAGE)
    assert page.status_code == 200
    # The field and the password stand in the dialog of the change.
    assert 'name="attach_urls"' in page.text and 'name="password"' in page.text
    assert 'id="change-urls"' in page.text


def test_without_the_right_no_entry_and_the_page_refuses(services: Services) -> None:
    client, user_id, _ = _browser(services, "metrics")
    assert f'href="{PAGE}"' not in client.get("/ui").text
    opened = client.get(PAGE)
    assert opened.status_code == 403
    assert "set_own_attach_urls" in opened.text
    token = csrf_of(client.get("/ui").text)
    sent = client.post(
        PAGE,
        data={"csrf_token": token, "attach_urls": SHARED, "password": UI_PASSWORD},
        follow_redirects=False,
    )
    assert sent.status_code == 403
    assert "set_own_attach_urls" in sent.text
    assert services.users.get_user(ADMIN, user_id).attach_urls == []


def test_the_holder_changes_its_own_list_and_no_other(services: Services) -> None:
    other = services.users.create_user(ADMIN, "other", [], [])
    services.repositories.users.save(
        services.repositories.users.get(other.id).model_copy(
            update={"attach_urls": [LOCAL]}
        )
    )
    client, user_id, _ = _browser(services, "attach.own")
    saved = _saved(client, f"{SHARED}\n\n{LOCAL}\n{SHARED}\n", password=UI_PASSWORD)
    assert "Saved. 2 kept." in saved
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED, LOCAL]
    page = client.get(PAGE).text
    assert f'<span class="mono">{SHARED}</span>' in page
    assert f"{SHARED}\n{LOCAL}</textarea>" in page
    assert services.users.get_user(ADMIN, other.id).attach_urls == [LOCAL]
    said = _newest(services)
    assert "attach_urls" in said and user_id in said
    # The user itself acts, no administrator.
    assert services.audit.list_activity(ADMIN, limit=1).items[0].user_id == user_id


@pytest.mark.parametrize("password", ["", "not the password"])
def test_a_wrong_or_missing_password_saves_nothing_and_counts(
    services: Services, password: str
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    refused = _saved(client, SHARED, password=password)
    assert "the password is not right" in refused
    # The dialog opens again with the error in it.
    assert 'id="change-urls"' in refused and "data-open" in refused
    assert services.users.get_user(ADMIN, user_id).attach_urls == []
    assert "typed a wrong password" in _newest(services)


def test_a_refused_address_names_the_rule_and_costs_no_attempt(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    _saved(client, SHARED, password=UI_PASSWORD)
    refused = _saved(client, "http://files.example.org/hidden/", password="wrong")
    assert "http only for 127.0.0.1" in refused
    assert "files.example.org/hidden" not in refused
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]
    assert "typed a wrong" not in _newest(services)


def test_with_a_second_factor_the_change_asks_a_code(
    master_key: None, services: Services
) -> None:
    services.vault.initialize()
    client, user_id, name = _browser(services, "attach.own")
    secret, codes = with_factor(services, name)
    # Adding a device ended the session: sign in with a code.
    try_sign_in(client, name, UI_PASSWORD)
    code_form(client, codes[0])
    assert 'name="code"' in client.get(PAGE).text
    for code in ("", "000000"):
        refused = _saved(client, SHARED, password=UI_PASSWORD, code=code)
        assert "the code is not right" in refused
    assert services.users.get_user(ADMIN, user_id).attach_urls == []
    saved = _saved(client, SHARED, password=UI_PASSWORD, code=code_after(secret))
    assert "Saved. 1 kept." in saved
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]


def test_the_page_shows_the_installations_addresses_unchangeable(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    assert "Of the installation" in client.get(PAGE).text
    installation = "https://shared.example.org/files/"
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [installation], HOST)
    page = client.get(PAGE).text
    assert f'<span class="mono">{installation}</span>' in page
    # Saving one's own list leaves the installation's as it is.
    _saved(client, SHARED, password=UI_PASSWORD)
    assert services.settings.live.current().attach_urls == [installation]
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]
