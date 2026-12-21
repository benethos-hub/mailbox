"""A user's own addresses the MCP server may fetch a file to attach from:
kept with the user, changed through the API and on the user's page, each
held to the rules the MCP server compares a URL by."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.activity import HOST

from ...conftest import ADMIN
from ...ui_helpers import post, signed_in

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"


def test_a_user_keeps_its_addresses(client: TestClient) -> None:
    made = client.post("/v1/users", json={"name": "files"}).json()
    assert made["attach_urls"] == []
    path = f"/v1/users/{made['id']}"
    changed = client.patch(path, json={"attach_urls": [SHARED, LOCAL, f" {SHARED} "]})
    assert changed.status_code == 200
    # Once each, in their order, without the spaces around them.
    assert changed.json()["attach_urls"] == [SHARED, LOCAL]
    assert client.get(path).json()["attach_urls"] == [SHARED, LOCAL]
    # Left out, they stay. An empty list takes them away.
    assert client.patch(path, json={"name": "renamed"}).json()["attach_urls"] == [
        SHARED,
        LOCAL,
    ]
    assert client.patch(path, json={"attach_urls": []}).json()["attach_urls"] == []
    given = client.post("/v1/users", json={"name": "given", "attach_urls": [LOCAL]})
    assert given.json()["attach_urls"] == [LOCAL]


def test_a_refused_address_names_the_rule_and_never_the_value(
    client: TestClient,
) -> None:
    made = client.post("/v1/users", json={"name": "files"}).json()
    path = f"/v1/users/{made['id']}"
    for value, rule in [
        ("http://files.example.org/hidden-part/", "http only for 127.0.0.1"),
        ("https://files.example.org/hidden-part/?q=1", "has no query"),
        ("https://who@files.example.org/hidden-part/", "names no user"),
    ]:
        refused = client.patch(path, json={"attach_urls": [SHARED, value]})
        assert refused.status_code == 400
        message = refused.json()["error"]["message"]
        assert "attach_urls" in message and rule in message
        assert "hidden" not in message
    assert client.get(path).json()["attach_urls"] == []
    created = client.post(
        "/v1/users",
        json={"name": "other", "attach_urls": ["ftp://files.example.org/hidden/"]},
    )
    assert created.status_code == 400
    assert "hidden" not in created.text


def test_a_change_of_the_addresses_is_in_the_audit(
    client: TestClient, services: Services
) -> None:
    made = client.post("/v1/users", json={"name": "files"}).json()
    client.patch(f"/v1/users/{made['id']}", json={"attach_urls": [SHARED]})
    newest = services.audit.list_activity(ADMIN, limit=1).items[0]
    said = newest.model_dump_json()
    assert "changed user" in said and "attach_urls" in said
    assert "files.example.org" not in said


def test_the_page_of_a_user_changes_its_addresses(services: Services) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    page = browser.get(f"/ui/users/{user.id}").text
    assert 'name="attach_urls"' in page
    form = {"name": "files", "attach_urls_shown": "1"}
    saved = post(
        browser,
        f"/ui/users/{user.id}",
        {**form, "attach_urls": f"{SHARED}\n\n{LOCAL}\n"},
    )
    assert saved.status_code == 200
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED, LOCAL]
    page = browser.get(f"/ui/users/{user.id}").text
    assert f"{SHARED}\n{LOCAL}</textarea>" in page
    refused = post(
        browser,
        f"/ui/users/{user.id}",
        {**form, "attach_urls": "http://files.example.org/hidden-part/"},
    )
    assert "http only for 127.0.0.1" in refused.text
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED, LOCAL]


def test_a_form_without_the_field_leaves_the_addresses(services: Services) -> None:
    browser = signed_in(services)
    user = services.users.create_user(ADMIN, "files", [], [], attach_urls=[SHARED])
    post(browser, f"/ui/users/{user.id}", {"name": "renamed"})
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED]


def _me(client: TestClient, user_id: str) -> list[str]:
    """What /v1/me answers a token of the user, which holds no right."""
    token = client.post(f"/v1/users/{user_id}/tokens", json={"name": "t"}).json()
    answer = client.get("/v1/me", headers={"Authorization": f"Bearer {token['token']}"})
    assert answer.status_code == 200
    urls: list[str] = answer.json()["attach_urls"]
    return urls


def test_me_answers_the_installations_addresses_then_the_users(
    client: TestClient, services: Services
) -> None:
    installation = "https://shared.example.org/files/"
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [installation, SHARED], HOST)
    made = client.post(
        "/v1/users", json={"name": "caller", "attach_urls": [LOCAL, SHARED]}
    ).json()
    # The installation's first, then the user's, each once.
    assert _me(client, made["id"]) == [installation, SHARED, LOCAL]
    # Every caller is told, the administrator too.
    assert client.get("/v1/me").json()["attach_urls"] == [installation, SHARED]


def test_a_change_shows_at_the_next_call(
    client: TestClient, services: Services
) -> None:
    made = client.post("/v1/users", json={"name": "caller"}).json()
    assert _me(client, made["id"]) == []
    client.patch(f"/v1/users/{made['id']}", json={"attach_urls": [LOCAL]})
    assert _me(client, made["id"]) == [LOCAL]
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [SHARED], HOST)
    assert _me(client, made["id"]) == [SHARED, LOCAL]
    live.set("attach_urls", [], HOST)
    assert _me(client, made["id"]) == [LOCAL]
