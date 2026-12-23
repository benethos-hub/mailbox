"""How an answer is written: in pieces, for so long, and what a client
that does not read it may hold, as uvicorn serves it on a loopback port."""

from __future__ import annotations

import json
import logging
import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

import anyio
import httpx
import pytest

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_mcp.serving import guards, server, writing
from benethos_mailbox_mcp.serving import http as http_serving
from benethos_mailbox_mcp.tools import handover

from ..attachment_helpers import serving as attachment
from .http_helpers import INITIALIZE, MCP_HEADERS, serving

MODERN = "2026-07-28"
LEGACY = "2025-06-18"
# More than the sockets between a server and its client hold.
DATA = b"x" * 12 * 1024 * 1024
CALL = {
    "name": "get_attachment",
    "arguments": {
        "account_id": "acc_1",
        "message_id": "msg_1",
        "attachment_id": "att_0",
        "as_file": True,
    },
}


class Service:
    """A service with one attachment, and how often it was fetched."""

    def __init__(self) -> None:
        self.fetched = 0
        self._attachment = attachment(DATA, "application/zip", "a.zip")

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/health":
            return httpx.Response(200, json={"status": "ok", "version": "0.0.0"})
        self.fetched += 1
        return self._attachment(request)

    def connect(self) -> MailboxClient:
        return MailboxClient(
            "https://mail.test", "tok", transport=httpx.MockTransport(self)
        )


@contextmanager
def served(service: Service) -> Iterator[str]:
    app = http_serving.http_app(
        server.build_server({"get_attachment"}, service.connect),
        path="/mcp",
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=None,
    )
    with serving(app) as url:
        yield url


def _headers(url: str, version: str) -> tuple[dict[str, str], dict[str, Any]]:
    """The headers and the params of a call at ``version``, after the
    handshake where it has one."""
    headers = {**MCP_HEADERS, "MCP-Protocol-Version": version}
    if version == MODERN:
        meta = {
            "io.modelcontextprotocol/protocolVersion": MODERN,
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        named = {"Mcp-Method": "tools/call", "Mcp-Name": "get_attachment"}
        return {**headers, **named}, {**CALL, "_meta": meta}
    begun = httpx.post(url, json=INITIALIZE, headers=MCP_HEADERS)
    headers["Mcp-Session-Id"] = begun.headers["mcp-session-id"]
    ready = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert httpx.post(url, json=ready, headers=headers).status_code == 202
    return headers, CALL


@contextmanager
def asking(url: str, version: str) -> Iterator[socket.socket]:
    """A client that asked for the file and reads what the test reads."""
    headers, params = _headers(url, version)
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": params}
    ).encode()
    at = urlsplit(url)
    lines = [f"POST {at.path} HTTP/1.1", f"Host: {at.netloc}", "Connection: close"]
    lines += ["Content-Type: application/json", f"Content-Length: {len(body)}"]
    lines += [f"{name}: {value}" for name, value in headers.items()]
    with socket.create_connection((at.hostname, at.port), timeout=20) as client:
        client.sendall("\r\n".join([*lines, "", ""]).encode() + body)
        yield client


def _rest(client: socket.socket) -> bytes:
    """What the server still sends, to the end of the connection."""
    parts = []
    while part := client.recv(1 << 20):
        parts.append(part)
    return b"".join(parts)


def _until(done: Any) -> None:
    end = time.monotonic() + 10
    while not done():
        assert time.monotonic() < end, "it did not come to that"
        time.sleep(0.01)


@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_a_file_nobody_takes_keeps_the_next_from_being_fetched(
    version: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The turn lasts until the client took the answer, not until the
    tool returned: however many ask, one file stands in memory."""
    monkeypatch.setattr(handover, "FILE_WAIT_SECONDS", 0.3)
    service = Service()
    with served(service) as url, asking(url, version) as first:
        assert first.recv(12) == b"HTTP/1.1 200"
        for _ in range(2):
            with asking(url, version) as second:
                assert b"another file is being handed over" in _rest(second)
        assert service.fetched == 1
        # Read to its end the file is whole, and the next one is fetched.
        assert _rest(first).count(b"eHh4") >= len(DATA) // 3 - 2000
        monkeypatch.setattr(handover, "FILE_WAIT_SECONDS", 10)
        with asking(url, version) as third:
            assert len(_rest(third)) > len(DATA)
    assert service.fetched == 2


@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_a_client_that_leaves_gives_the_turn_back(version: str) -> None:
    service = Service()
    with served(service) as url:
        with asking(url, version) as first:
            assert first.recv(12) == b"HTTP/1.1 200"
        with asking(url, version) as second:
            assert len(_rest(second)) > len(DATA)
    assert service.fetched == 2


@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_an_answer_is_written_for_so_long(
    version: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Then the connection is closed and the turn is free, though the
    client that reads nothing is still there."""
    monkeypatch.setattr(writing, "WRITE_SECONDS", 1)
    service = Service()
    with (
        caplog.at_level(logging.WARNING, writing.__name__),
        served(service) as url,
        asking(url, version) as first,
    ):
        assert first.recv(12) == b"HTTP/1.1 200"
        with asking(url, version) as second:
            assert len(_rest(second)) > len(DATA)
        assert service.fetched == 2
        assert len(_rest(first)) < len(DATA)
    assert "did not take its answer within 1 seconds" in caplog.text


async def _sent(message: dict[str, Any]) -> list[dict[str, Any]]:
    """What the server is handed for ``message``."""
    handed: list[dict[str, Any]] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        await send(message)

    async def send(piece: Any) -> None:
        handed.append(piece)

    async def receive() -> Any:
        return {"type": "http.request"}

    await writing.in_pieces(app)({"type": "http"}, receive, send)
    return handed


@pytest.mark.parametrize(
    ("size", "pieces"),
    [(0, [0]), (1, [1]), (writing.PIECE, [writing.PIECE])]
    + [(2 * writing.PIECE + 5, [writing.PIECE, writing.PIECE, 5])],
)
@pytest.mark.parametrize("more", [True, False])
async def test_a_body_goes_out_in_pieces(
    size: int, pieces: list[int], more: bool
) -> None:
    """Whole and in order, and only its last piece ends the answer."""
    body = bytes(range(256)) * (size // 256 + 1)
    message = {"type": "http.response.body", "body": body[:size], "more_body": more}
    handed = await _sent(message)
    assert [len(piece["body"]) for piece in handed] == pieces
    assert b"".join(piece["body"] for piece in handed) == body[:size]
    ends = [piece["more_body"] for piece in handed]
    assert ends == [True] * (len(pieces) - 1) + [more]


async def test_a_stream_is_not_ended_between_its_notices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The bound counts for each notice written, not for the time a
    client listens."""
    monkeypatch.setattr(writing, "WRITE_SECONDS", 0.05)
    handed = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        for more in (True, False):
            await send({"type": "http.response.body", "body": b"x", "more_body": more})
            await anyio.sleep(0.1)

    async def send(piece: Any) -> None:
        handed.append(piece["more_body"])

    async def receive() -> Any:
        return {"type": "http.request"}

    await writing.in_pieces(app)({"type": "http"}, receive, send)
    assert handed == [True, False]
