"""The page of a user's own addresses to fetch a file from: for the
holder of set_own_attach_urls alone, and only the caller's own list."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST

from ...conftest import ADMIN, browser_user
from ...ui_helpers import csrf_of, post, sign_in

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"
PAGE = "/ui/attach-urls"


def _browser(services: Services, *service: str) -> tuple[TestClient, str]:
    client = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_user(services, service=list(service))
    sign_in(client, name, password)
    [user] = [u for u in services.users.list_users(ADMIN) if u.name == name]
    return client, user.id


def test_the_holder_of_the_right_finds_the_page_in_the_menu(
    services: Services,
) -> None:
    client, _ = _browser(services, "attach.own")
    assert f'href="{PAGE}"' in client.get("/ui").text
    page = client.get(PAGE)
    assert page.status_code == 200
    assert 'name="attach_urls"' in page.text


def test_without_the_right_no_entry_and_the_page_refuses(services: Services) -> None:
    client, user_id = _browser(services, "metrics")
    assert f'href="{PAGE}"' not in client.get("/ui").text
    opened = client.get(PAGE)
    assert opened.status_code == 403
    assert "set_own_attach_urls" in opened.text
    token = csrf_of(client.get("/ui").text)
    sent = client.post(
        PAGE,
        data={"csrf_token": token, "attach_urls": SHARED},
        follow_redirects=False,
    )
    assert sent.status_code == 403
    assert "set_own_attach_urls" in sent.text
    assert services.users.get_user(ADMIN, user_id).attach_urls == []


def test_the_holder_changes_its_own_list_and_no_other(services: Services) -> None:
    other = services.users.create_user(ADMIN, "other", [], [], attach_urls=[LOCAL])
    client, user_id = _browser(services, "attach.own")
    saved = post(client, PAGE, {"attach_urls": f"{SHARED}\n\n{LOCAL}\n{SHARED}\n"})
    assert "Saved. 2 kept." in saved.text
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED, LOCAL]
    assert f"{SHARED}\n{LOCAL}</textarea>" in client.get(PAGE).text
    assert services.users.get_user(ADMIN, other.id).attach_urls == [LOCAL]
    newest = services.audit.list_activity(ADMIN, limit=1).items[0]
    said = newest.model_dump_json()
    assert "attach_urls" in said and user_id in said
    # The user itself acts, no administrator.
    assert newest.user_id == user_id


def test_a_refused_address_names_the_rule_and_keeps_the_list(
    services: Services,
) -> None:
    client, user_id = _browser(services, "attach.own")
    post(client, PAGE, {"attach_urls": SHARED})
    refused = post(client, PAGE, {"attach_urls": "http://files.example.org/hidden/"})
    assert "http only for 127.0.0.1" in refused.text
    assert "files.example.org/hidden" not in refused.text
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]


def test_the_page_shows_the_installations_addresses_unchangeable(
    services: Services,
) -> None:
    client, user_id = _browser(services, "attach.own")
    assert "Of the installation" in client.get(PAGE).text
    installation = "https://shared.example.org/files/"
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [installation], HOST)
    page = client.get(PAGE).text
    assert f'<span class="mono">{installation}</span>' in page
    # Saving one's own list leaves the installation's as it is.
    post(client, PAGE, {"attach_urls": SHARED})
    assert services.settings.live.current().attach_urls == [installation]
    assert services.users.get_user(ADMIN, user_id).attach_urls == [SHARED]
