"""A download names the charset of a text only where its part named one
Python decodes text with, never a UTF-8 the bytes need not be. Every
answer of the service tells a browser not to guess its type. A failure
nobody expected answers 500 in the shape of its front end, once."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Attachment, Grant
from benethos_mailbox_service.web import UNEXPECTED
from benethos_mailbox_service.web.limits import RequestLimits
from benethos_mailbox_service.web.responses import Unexpected, download

from ..clocks import Seconds
from ..conftest import bearer_for


def test_a_text_names_the_charset_of_its_part() -> None:
    sent = download(b"Gr\xfc\xdfe", "note.txt", "text/plain", "iso-8859-1")
    assert sent.headers["content-type"] == "text/plain; charset=iso-8859-1"


@pytest.mark.parametrize("charset", [None, "base64", "no-such-charset", "x; y=z"])
def test_a_text_without_a_known_charset_names_none(charset: str | None) -> None:
    sent = download(b"data", "note.txt", "text/plain", charset)
    assert sent.headers["content-type"] == "text/plain"


@pytest.mark.parametrize("charset", [None, "utf-8"])
@pytest.mark.parametrize("media_type", ["text/h\ufffd", "text/html\x0bfoo", "x"])
def test_a_type_no_header_can_carry_is_sent_as_bytes(
    media_type: str, charset: str | None
) -> None:
    sent = download(b"x", "a.bin", media_type, charset)
    assert sent.headers["content-type"] == "application/octet-stream"


def test_a_name_with_a_slash_is_written_as_the_header_takes_it() -> None:
    sent = download(b"x", "a/b \\ c.txt", "text/plain")
    assert sent.headers["content-disposition"] == (
        "attachment; filename*=UTF-8''a%2Fb%20%5C%20c.txt"
    )


def _nosniff_once(answer: httpx.Response) -> bool:
    return answer.headers.get_list("x-content-type-options") == ["nosniff"]


def test_an_attachment_comes_in_its_own_type_as_a_download(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    """The OpenAPI document names any type for it: the attachment's own,
    never rendered, since the answer is a file to save and names nosniff."""
    adapter = services.adapters.get(account_id)
    adapter.messages[0].attachments.append(
        Attachment(id="att_0", filename="page.html", content_type="text/html", size=4)
    )
    adapter.attachment_data[("m0", "att_0")] = b"<b>x"
    got = app_client.get(
        f"/v1/accounts/{account_id}/messages/m0/attachments/att_0",
        headers=bearer_for(
            services, Grant(accounts=[account_id], allow=["get_attachment"])
        ),
    )
    assert got.status_code == 200
    assert got.content == b"<b>x"
    assert got.headers["content-type"] == "text/html"
    assert got.headers["content-disposition"].startswith("attachment;")
    assert _nosniff_once(got)


def test_every_answer_of_the_api_names_nosniff_once(
    app_client: TestClient, services: Services
) -> None:
    token = bearer_for(services)  # a user exists, so a missing token is a 401
    health = app_client.get("/health")
    unsigned = app_client.get("/v1/me")
    missing = app_client.get("/nothing-here")
    schema = app_client.get("/v1/openapi.json", headers=token)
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


def _failing(settings: Settings, services: Services) -> FastAPI:
    """The service with two routes that fail as a bug would, one under the
    API and one under the UI, and one that fails after its answer began."""
    app = create_app(settings, services)

    def boom() -> None:
        raise RuntimeError("boom with value")

    def late() -> StreamingResponse:
        def body() -> Iterator[bytes]:
            yield b"first"
            raise RuntimeError("late boom")

        return StreamingResponse(body(), media_type="text/plain")

    app.add_api_route("/v1/boom", boom)
    app.add_api_route("/ui/boom", boom)
    app.add_api_route("/v1/late", late)
    return app


def _failures(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.name.endswith(".activity.http.request_failed")
    ]


def test_an_unexpected_failure_of_the_api_answers_the_envelope(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client = TestClient(_failing(settings, services), raise_server_exceptions=False)

    answer = client.get("/v1/boom")

    assert answer.status_code == 500
    assert answer.headers["content-type"] == "application/json"
    assert answer.json() == {"error": {"code": "internal_error", "message": UNEXPECTED}}
    assert "boom" not in answer.text and "value" not in answer.text
    assert "RuntimeError" not in answer.text
    assert _nosniff_once(answer)
    [line] = _failures(caplog)
    assert line.levelno == logging.ERROR
    assert line.exc_info is not None and str(line.exc_info[1]) == "boom with value"


def test_an_unexpected_failure_of_the_ui_answers_the_error_page(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client = TestClient(_failing(settings, services), raise_server_exceptions=False)

    page = client.get("/ui/boom")

    assert page.status_code == 500
    assert page.headers["content-type"].startswith("text/html")
    assert UNEXPECTED in page.text
    assert "boom with value" not in page.text and "RuntimeError" not in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-store"
    assert _nosniff_once(page)
    assert len(_failures(caplog)) == 1


def test_a_failure_after_the_answer_began_sends_nothing_more() -> None:
    sent: list[Message] = []

    async def began(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"first", "more_body": True})
        raise RuntimeError("late boom")

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(message: Message) -> None:
        sent.append(message)

    layer = Unexpected(began, answer=lambda request, exc: Response("second"))

    with pytest.raises(RuntimeError, match="late boom"):
        asyncio.run(layer({"type": "http", "path": "/v1/late"}, receive, send))
    assert [m.get("body") for m in sent] == [None, b"first"]


def test_the_service_raises_a_late_failure_on_to_the_web_server(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    # A streamed answer listens for the caller to leave, which reads the
    # request, and nobody unknown is read from.
    client = TestClient(_failing(settings, services), headers=bearer_for(services))

    # The web server ends the connection and logs it.
    with pytest.raises(RuntimeError, match="late boom"):
        client.get("/v1/late")
    assert _failures(caplog) == []


def test_an_attachment_whose_type_no_header_can_carry_downloads(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.messages[0].attachments.append(
        Attachment(
            id="att_0", filename="a.pdf", content_type="application/p\xe4df", size=4
        )
    )
    adapter.attachment_data[("m0", "att_0")] = b"%PDF"
    got = app_client.get(
        f"/v1/accounts/{account_id}/messages/m0/attachments/att_0",
        headers=bearer_for(
            services, Grant(accounts=[account_id], allow=["get_attachment"])
        ),
    )
    assert got.status_code == 200
    assert got.headers["content-type"] == "application/octet-stream"
