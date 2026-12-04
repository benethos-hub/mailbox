"""A download names the charset of a text only where its part named one
Python decodes text with, never a UTF-8 the bytes need not be. Every
answer of the service tells a browser not to guess its type."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.web.limits import RequestLimits
from benethos_mailbox_service.web.responses import download

from ..clocks import Seconds
from ..conftest import bearer_for


def test_a_text_names_the_charset_of_its_part() -> None:
    sent = download(b"Gr\xfc\xdfe", "note.txt", "text/plain", "iso-8859-1")
    assert sent.headers["content-type"] == "text/plain; charset=iso-8859-1"


@pytest.mark.parametrize("charset", [None, "base64", "no-such-charset", "x; y=z"])
def test_a_text_without_a_known_charset_names_none(charset: str | None) -> None:
    sent = download(b"data", "note.txt", "text/plain", charset)
    assert sent.headers["content-type"] == "text/plain"


def _nosniff_once(answer: httpx.Response) -> bool:
    return answer.headers.get_list("x-content-type-options") == ["nosniff"]


def test_every_answer_of_the_api_names_nosniff_once(
    app_client: TestClient, services: Services
) -> None:
    bearer_for(services)  # a user exists, so a missing token is a 401
    health = app_client.get("/health")
    unsigned = app_client.get("/v1/me")
    missing = app_client.get("/nothing-here")
    schema = app_client.get("/openapi.json")
    assert [a.status_code for a in (health, unsigned, missing, schema)] == [
        200,
        401,
        404,
        200,
    ]
    assert all(_nosniff_once(a) for a in (health, unsigned, missing, schema))


def test_a_page_of_the_ui_names_nosniff_once(ui: TestClient) -> None:
    page = ui.get("/ui")
    assert page.status_code == 200
    assert _nosniff_once(page)


def test_a_refusal_of_the_limit_names_nosniff_once(
    settings: Settings, services: Services
) -> None:
    app = create_app(settings, services)
    app.state.request_limits = RequestLimits(0, 1, Seconds(0.0))
    client = TestClient(app)
    client.get("/nothing-here")
    api = client.get("/nothing-here")
    page = client.get("/ui/login")
    assert [api.status_code, page.status_code] == [429, 429]
    assert _nosniff_once(api)
    assert _nosniff_once(page)
