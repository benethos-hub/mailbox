"""A NUL in what a request carries. PostgreSQL takes none in a text, so
none in a path or a query of a signed-in caller goes further than the
sign-in."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ..conftest import admin_bearer, bearer_for

pytestmark = pytest.mark.usefixtures("master_key")

REFUSED = {
    "error": {
        "code": "bad_request",
        "message": "the path or the query holds a NUL character",
    }
}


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
