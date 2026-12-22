"""A user's own addresses to fetch a file from, on the tab Settings of
the own page: for the holder of set_own_attach_urls alone, only the
caller's own list, edited in the page and saved once after the password
once more, and a code with a second factor. A list as it was asks
nothing."""

from __future__ import annotations

import re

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
OTHER = "https://other.example.org/files/"
PAGE = "/ui/attach-urls"


def _browser(services: Services, *service: str) -> tuple[TestClient, str, str]:
    client = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_user(services, service=list(service))
    sign_in(client, name, password)
    [user] = [u for u in services.users.list_users(ADMIN) if u.name == name]
    return client, user.id, name


def _tab(user_id: str) -> str:
    """The tab Settings of the user's own page, where its list is."""
    return f"/ui/users/{user_id}?tab=settings"


def _saved(client: TestClient, urls: list[str], **proof: str) -> str:
    return post(client, PAGE, {"attach_urls": urls, **proof}).text


def _kept(services: Services, user_id: str, urls: list[str]) -> None:
    user = services.repositories.users.get(user_id)
    services.repositories.users.save(user.model_copy(update={"attach_urls": urls}))


def _newest(services: Services) -> str:
    return services.audit.list_activity(ADMIN, limit=1).items[0].model_dump_json()


def _notice(page: str) -> str:
    found = re.search(r'<div class="notice err" role="alert">(.*?)</div>', page)
    assert found is not None
    return found.group(1)


def _field(entry: str) -> str:
    return f'name="attach_urls" value="{entry}"'


def test_the_holder_of_the_right_finds_the_list_on_its_own_page(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    assert f'href="{PAGE}"' not in client.get("/ui").text
    _kept(services, user_id, [SHARED, LOCAL])
    page = client.get(_tab(user_id))
    assert page.status_code == 200
    # A field per entry with its Remove, a field for a new one, one Save
    # that shows the changes first, and the list the service holds for
    # the script. The password is asked in the dialog after Save.
    for entry in (SHARED, LOCAL):
        assert _field(entry) in page.text
        assert f'aria-label="Remove {entry}"' in page.text
    assert "data-list-new" in page.text and 'name="password"' not in page.text
    assert 'name="step" value="review"' in page.text
    assert f'data-list-was=\'["{SHARED}", "{LOCAL}"]\'' in page.text
    assert f'action="{PAGE}"' in page.text and "<textarea" not in page.text


def test_without_the_right_the_list_is_read_and_the_save_refused(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "metrics")
    _kept(services, user_id, [LOCAL])
    opened = client.get(_tab(user_id))
    assert opened.status_code == 200
    assert "Addresses to fetch files from" in opened.text
    assert "data-list-new" not in opened.text
    token = csrf_of(client.get("/ui").text)
    sent = client.post(
        PAGE,
        data={"csrf_token": token, "attach_urls": SHARED, "password": UI_PASSWORD},
        follow_redirects=False,
    )
    assert sent.status_code == 403
    assert "set_own_attach_urls" in sent.text
    assert services.users.get_user(ADMIN, user_id).attach_urls == [LOCAL]


def test_several_changes_are_saved_at_once_on_the_own_list_alone(
    services: Services,
) -> None:
    other = services.users.create_user(ADMIN, "other", [], [])
    _kept(services, other.id, [LOCAL])
    client, user_id, _ = _browser(services, "attach.own")
    _kept(services, user_id, [SHARED, LOCAL])
    # SHARED taken out by its emptied field, OTHER added in the new one.
    saved = _saved(client, ["", LOCAL, OTHER], password=UI_PASSWORD)
    assert "Saved. 2 kept." in saved
    assert services.users.get_user(ADMIN, user_id).attach_urls == [LOCAL, OTHER]
    assert services.users.get_user(ADMIN, other.id).attach_urls == [LOCAL]
    said = _newest(services)
    assert "attach_urls" in said and user_id in said
    # The user itself acts, no administrator, and once.
    assert services.audit.list_activity(ADMIN, limit=1).items[0].user_id == user_id
    assert "None kept." in _saved(client, [""], password=UI_PASSWORD)
    assert services.users.get_user(ADMIN, user_id).attach_urls == []


def test_a_list_as_it_was_asks_nothing_and_saves_nothing(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    _kept(services, user_id, [SHARED])
    before = _newest(services)
    assert "Nothing changed." in _saved(client, [SHARED, ""])
    assert _newest(services) == before
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]


@pytest.mark.parametrize("password", ["", "not the password"])
def test_a_wrong_or_missing_password_saves_nothing_and_keeps_the_list_typed(
    services: Services, password: str
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    _kept(services, user_id, [LOCAL])
    refused = post(client, PAGE, {"attach_urls": [LOCAL, OTHER], "password": password})
    assert refused.status_code == 400
    assert _notice(refused.text) == "Your password is not right."
    # What was typed shows again, the list held stays as it was.
    assert _field(LOCAL) in refused.text and _field(OTHER) in refused.text
    assert f"data-list-was='[\"{LOCAL}\"]'" in refused.text
    assert services.users.get_user(ADMIN, user_id).attach_urls == [LOCAL]
    assert "typed a wrong password" in _newest(services)


def test_a_refused_address_names_the_rule_and_costs_no_attempt(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    _saved(client, [SHARED], password=UI_PASSWORD)
    hidden = "http://files.example.org/hidden/"
    refused = _saved(client, [SHARED, hidden], password="wrong")
    notice = _notice(refused)
    assert "http only for 127.0.0.1" in notice and "files.example.org" not in notice
    assert _field(hidden) in refused
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]
    assert "typed a wrong" not in _newest(services)


def test_with_a_second_factor_the_save_asks_a_code(
    master_key: None, services: Services
) -> None:
    services.vault.initialize()
    client, user_id, name = _browser(services, "attach.own")
    secret, codes = with_factor(services, name)
    # Adding a device ended the session: sign in with a code.
    try_sign_in(client, name, UI_PASSWORD)
    code_form(client, codes[0])
    assert 'name="code"' in _saved(client, [SHARED], step="review")
    for code in ("", "000000"):
        refused = _saved(client, [SHARED], password=UI_PASSWORD, code=code)
        assert "The code is not right" in refused
    assert services.users.get_user(ADMIN, user_id).attach_urls == []
    saved = _saved(client, [SHARED], password=UI_PASSWORD, code=code_after(secret))
    assert "Saved. 1 kept." in saved
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]


def test_the_page_shows_the_installations_addresses_unchangeable(
    services: Services,
) -> None:
    client, user_id, _ = _browser(services, "attach.own")
    assert "Addresses of the installation" in client.get(_tab(user_id)).text
    installation = "https://shared.example.org/files/"
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [installation], HOST)
    page = client.get(_tab(user_id)).text
    assert f'<span class="mono">{installation}</span>' in page
    assert _field(installation) not in page
    # Saving one's own list leaves the installation's as it is.
    _saved(client, [SHARED], password=UI_PASSWORD)
    assert services.settings.live.current().attach_urls == [installation]
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]
