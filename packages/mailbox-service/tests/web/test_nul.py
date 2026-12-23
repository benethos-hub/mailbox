"""A NUL in what a request carries. PostgreSQL takes none in a text, so
none in a path or a query of a signed-in caller goes further than the
sign-in, and none anywhere is a failure of the service.
``tests/postgres/test_server_nul.py`` holds the service on PostgreSQL to
the same."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Message

from ..conftest import admin_bearer, bearer_for
from ..nul_helpers import (
    World,
    refused_connect_is_audited,
    the_round_of_the_webhooks_goes_on,
    walk_the_api,
    walk_the_pages,
)
from .half_helpers import walk_the_bodies

pytestmark = pytest.mark.usefixtures("master_key")

REFUSED = {
    "error": {
        "code": "bad_request",
        "message": "the path or the query holds a NUL character",
    }
}


@pytest.fixture
def world(messages: list[Message], tmp_path: Path) -> Iterator[World]:
    built = World(messages, storage="sqlite", data_dir=tmp_path)
    yield built
    built.services.close()


@pytest.mark.parametrize(
    "path",
    [
        "/v1/accounts/a%00b",
        "/v1/accounts?q=a%00b",
        "/v1/audit?user=%00",
        "/v1/audit?a%00b=1",
        "/v1/me?unknown=%00",
    ],
)
def test_a_signed_in_caller_of_the_api_is_told(
    app_client: TestClient, services: Services, path: str
) -> None:
    """Before its right to the operation is asked for as well."""
    for bearer in (admin_bearer(services), bearer_for(services)):
        answer = app_client.get(path, headers=bearer)
        assert (answer.status_code, answer.json()) == (400, REFUSED)


def test_a_percent_sign_that_was_escaped_is_no_nul(
    app_client: TestClient, services: Services
) -> None:
    bearer = admin_bearer(services)
    assert app_client.get("/v1/audit?user=%2500", headers=bearer).status_code == 200


def test_a_signed_in_browser_is_told_on_a_page(ui: TestClient) -> None:
    for path in ("/ui/users/a%00b", "/ui/sends?account=a%00b"):
        answer = ui.get(path)
        assert answer.status_code == 400
        assert "text/html" in answer.headers["content-type"]
        assert "The path or the query holds a NUL character." in answer.text


def test_the_sign_in_comes_first(app_client: TestClient, services: Services) -> None:
    """Without one, each answers as it does without the NUL."""
    admin_bearer(services)
    for headers in ({}, {"Authorization": "Bearer mbx_wrong"}):
        answer = app_client.get("/v1/accounts/a%00b", headers=headers)
        assert answer.status_code == 401
    assert app_client.get("/v1/links/a%00b").status_code == 404
    page = app_client.get("/ui/users/a%00b", follow_redirects=False)
    assert page.status_code == 303
    assert page.headers["location"].startswith("/ui/login?next=")


def test_a_nul_in_any_input_of_the_api_is_no_failure(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(world.app, raise_server_exceptions=False) as client:
        walked = walk_the_api(world, client, monkeypatch)
    assert walked.failed == []
    # The secret of a link is its credential: nobody signs in there.
    assert walked.let_through == {"GET /v1/links/{secret}"}


def test_half_of_a_character_in_any_body_of_the_api_is_no_failure(world: World) -> None:
    """JSON can carry a lone surrogate, and UTF-8 cannot: a refusal that
    names what it refuses must be written all the same, and an id that
    holds one is the id of no record. Should this fail,
    run it with ``-n 0``: pytest-xdist cannot hand on the log it captured."""
    with TestClient(world.app, raise_server_exceptions=False) as client:
        sent, failed = walk_the_bodies(world, client)
    assert failed == []
    assert sent > 60


def test_an_id_with_half_of_a_character_is_the_id_of_no_message(world: World) -> None:
    path = f"/v1/accounts/{world.last['account_id']}"
    client = TestClient(
        world.app,
        headers={**world.bearer, "Content-Type": "application/json"},
        raise_server_exceptions=False,
    )
    half = '"message_id": "a\\ud800b"'
    mail = '"to": [{"email": "you@example.org"}], "subject": "s", "text": "t"'
    for named in (
        f'"reference": {{{half}, "action": "reply"}}',
        f'"attachments_from": [{{{half}, "attachment_id": "1"}}]',
    ):
        for way in ("drafts", "send"):
            answer = client.post(f"{path}/{way}", content=f"{{{mail}, {named}}}")
            assert answer.status_code == 404, answer.text
            assert "a\ufffdb not found" in answer.json()["error"]["message"]
    found = client.post(f"{path}/messages/summaries", content='{"ids": ["a\\ud800b"]}')
    assert (found.status_code, found.json()) == (200, {"items": []})


def test_a_refusal_shows_half_of_a_character_as_its_replacement(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    account, message = world.last["account_id"], world.last["message_id"]
    client = TestClient(world.app, headers=world.bearer, raise_server_exceptions=False)

    def answer(method: str, path: str, body: str) -> tuple[int, str]:
        sent = client.request(
            method, path, content=body, headers={"Content-Type": "application/json"}
        )
        return sent.status_code, sent.text

    moved = answer(
        "PATCH",
        f"/v1/accounts/{account}/messages/{message}",
        '{"folder_ids": ["f\\ud800"]}',
    )
    assert moved[0] == 404
    assert "folder f\ufffd not found" in moved[1]
    # The name of a credential stands in the place of a wrong value.
    wrong = answer(
        "PATCH", f"/v1/accounts/{account}", '{"credentials": {"p\\ud800": []}}'
    )
    assert wrong[0] == 422
    assert "p\ufffd" in wrong[1]
    assert [r for r in caplog.records if r.name.endswith("request_failed")] == []


def test_a_nul_in_any_input_of_the_pages_is_no_failure(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(world.app, raise_server_exceptions=False) as client:
        walked = walk_the_pages(world, client, monkeypatch)
    assert walked.failed == []
    # The steps of a sign-in, which read no session.
    assert walked.let_through == {
        "GET /ui/login/code",
        "GET /ui/connect/login",
        "GET /ui/connect/consent",
        "GET /ui/oauth/{provider}/callback",
    }


def test_a_refused_connect_with_a_nul_is_in_the_audit(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    refused_connect_is_audited(world, caplog)


@pytest.mark.parametrize("character", ["\x00", "\n", "\u200b"])
def test_a_character_nobody_sees_is_refused_in_the_url_of_a_webhook(
    world: World, character: str
) -> None:
    """In the shape of a URL as well: a store would hold it, and a move to
    PostgreSQL stop at it."""
    client = TestClient(world.app, headers=world.bearer, raise_server_exceptions=False)
    held = "https://hooks.example.org/mail"
    hook = client.post("/v1/webhooks", json={"url": held}).json()
    path = f"/v1/webhooks/{hook['id']}"
    for url in (
        f"https://hooks.example.org/a{character}b",
        f"https://hooks.exa{character}mple.org/x",
    ):
        made = client.post("/v1/webhooks", json={"url": url})
        changed = client.patch(path, json={"url": url})
        assert (made.status_code, changed.status_code) == (400, 400), repr(url)
        assert "the webhook url must not hold" in made.json()["error"]["message"]
    assert client.get(path).json()["url"] == held


async def test_a_webhook_for_an_account_with_a_nul_ends_no_round(world: World) -> None:
    await the_round_of_the_webhooks_goes_on(world)


def test_a_nul_in_the_name_of_a_credential_is_refused(world: World) -> None:
    """On SQLite as well, which would keep it: a move to PostgreSQL would
    stop at it."""
    client = TestClient(world.app, headers=world.bearer, raise_server_exceptions=False)
    named = {"credentials": {"a\x00b": "x"}}
    new = {"provider": "memory", "email": "new@example.org", **named}
    for answer in (
        client.post("/v1/accounts", json=new),
        client.patch(f"/v1/accounts/{world.last['account_id']}", json=named),
    ):
        assert answer.status_code == 400
        said = answer.json()["error"]["message"]
        assert said.startswith("the name of a credential must not hold")


@pytest.mark.parametrize(("length", "status"), [(64, 201), (65, 400), (20_000, 400)])
def test_the_name_of_a_credential_has_a_longest_length(
    world: World, length: int, status: int
) -> None:
    """It is part of a key, which PostgreSQL holds to some thousand bytes
    after it packed them: hence a name that does not pack."""
    name = secrets.token_hex(length)[:length]
    client = TestClient(world.app, headers=world.bearer, raise_server_exceptions=False)
    body = {
        "provider": "memory",
        "email": "new@example.org",
        "credentials": {name: "x"},
    }
    assert client.post("/v1/accounts", json=body).status_code == status
    patched = client.patch(
        f"/v1/accounts/{world.last['account_id']}", json={"credentials": {name: "x"}}
    )
    assert patched.status_code == (200 if status == 201 else status)
