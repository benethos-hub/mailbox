"""A sign-in at the provider that fails goes back where it began: the
connect page with the address in its field for a new account, the
account's page for one signed in again. The messages name the provider
as its button does, and a renewed sign-in says so."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import browser_admin
from ...oauth_fake import TokenEndpoint, granted, id_token
from ...ui_helpers import sign_in
from .oauth_page_helpers import build, start_sign_in

pytestmark = pytest.mark.usefixtures("master_key")


@pytest.fixture
def signed_in_admin() -> tuple[TestClient, Services]:
    endpoint = TokenEndpoint(
        granted("at-1", "rt-1", id_token=id_token(email="me@example.org", name="Me")),
        granted("at-2", "rt-2", id_token=id_token(email="me@example.org")),
    )
    client, services = build(endpoint)
    sign_in(client, *browser_admin(services))
    return client, services


def _state(client: TestClient, **fields: str) -> str:
    location = start_sign_in(client, **fields).headers["location"]
    return parse_qs(urlsplit(location).query)["state"][0]


def _back(client: TestClient, state: str, **query: str) -> tuple[str, str]:
    """Back from the provider: where it led, and the page."""
    answer = client.get("/ui/oauth/microsoft/finish", params={"state": state, **query})
    return answer.url.path, answer.text


def test_a_new_account_refused_goes_back_to_connect_with_its_address(
    signed_in_admin: tuple[TestClient, Services],
) -> None:
    client, _ = signed_in_admin
    state = _state(client, login_hint="new@example.org")
    path, page = _back(
        client, state, error="access_denied", error_description="the user said no"
    )
    assert path == "/ui/accounts/new"
    assert "Microsoft did not sign in: the user said no" in page
    assert re.search(r'<input[^>]*name="email"[^>]*value="new@example.org"', page)
    # Kept once: the next visit starts empty.
    again = client.get("/ui/accounts/new").text
    assert 'value="new@example.org"' not in again


def test_an_account_signed_in_again_goes_back_to_its_page(
    signed_in_admin: tuple[TestClient, Services],
) -> None:
    client, services = signed_in_admin
    path, page = _back(client, _state(client), code="the-code")
    assert "me@example.org connected." in page
    [account_id] = services.adapters.ids()
    state = _state(client, account_id=account_id)
    path, page = _back(client, state, error="access_denied")
    assert path == f"/ui/accounts/{account_id}"
    assert "Microsoft did not sign in" in page
    path, page = _back(client, _state(client, account_id=account_id), code="c2")
    assert path == f"/ui/accounts/{account_id}"
    assert "me@example.org signed in again." in page
