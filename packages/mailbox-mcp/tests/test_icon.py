"""The server's icon in its server info: one small PNG inline, the same
for every way the server is built."""

from __future__ import annotations

import base64
import json
from importlib import resources
from typing import Any

import pytest
from mcp.types import Icon
from starlette.testclient import TestClient

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_mcp import protected, server, transport
from benethos_mailbox_mcp.callers import Way

from .callers_helpers import ALICE, Service, app_of
from .rights_helpers import EVERY_OPERATION, ME, connected

PREFIX = "data:image/png;base64,"
TOKEN = "s3cret-token"  # pragma: allowlist secret
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _client() -> MailboxClient:
    return MailboxClient("https://mail.test", "tok")


def _png(icon: Icon) -> bytes:
    assert icon.src.startswith(PREFIX)
    return base64.b64decode(icon.src.removeprefix(PREFIX), validate=True)


def _size(png: bytes) -> tuple[int, int]:
    width, height = (int.from_bytes(png[at : at + 4], "big") for at in (16, 20))
    return width, height


def test_the_icon_is_a_small_square_png() -> None:
    icon = server.icon()
    png = _png(icon)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = _size(png)
    assert width == height
    assert 64 <= width <= 128
    assert len(png) < 8_000
    assert icon.mime_type == "image/png"
    assert icon.sizes == [f"{width}x{height}"]


def test_the_icon_is_the_file_the_package_ships() -> None:
    shipped = resources.files("benethos_mailbox_mcp").joinpath("icon.png")
    assert _png(server.icon()) == shipped.read_bytes()


PUBLIC = "https://mcp.example.org/mcp"
CONNECTED = {
    **ME,
    "user_id": "usr_alice",
    "connection": {"app_id": "app-1", "app_name": "Reader", "resources": [PUBLIC]},
}


def _shared_token() -> Any:
    return transport.http_app(
        server.build_server(EVERY_OPERATION, _client),
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=TOKEN,
    )


def _catalogue() -> Any:
    return transport.http_app(
        server.build_catalogue(transport="streamable-http"),
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
    )


def _oauth() -> Any:
    service = Service()
    service.answers[TOKEN] = (200, CONNECTED)
    built = server.build_passthrough(service.connect, 60, way=Way(PUBLIC))
    return transport.http_app(
        built,
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=None,
        callers=server.callers_of(built),
        protected=protected.Protected(PUBLIC, "https://auth.example.org"),
    )


def _passthrough() -> Any:
    service = Service()
    service.answers[TOKEN] = service.answers[ALICE]
    return app_of(service)


@pytest.mark.parametrize(
    "app",
    [_shared_token, _catalogue, _passthrough, _oauth],
    ids=["shared-token", "catalogue", "passthrough", "oauth"],
)
def test_every_way_names_the_one_icon(app: Any) -> None:
    """In the answer to initialize, as a client reads it, behind the guard
    or the door of each way."""
    with TestClient(app(), base_url="http://127.0.0.1:8000") as client:
        answer = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {TOKEN}"},
        )
    assert answer.status_code == 200
    icons = _result(answer.text)["serverInfo"]["icons"]
    assert [Icon.model_validate(icon) for icon in icons] == [server.icon()]


async def test_a_client_reads_the_icon_from_initialize() -> None:
    """Over the SDK's own runner, as stdio has it."""
    async with connected(server.build_catalogue()) as client:
        info = client.session.server_info
    assert info is not None
    assert info.icons == [server.icon()]


def _result(text: str) -> dict[str, Any]:
    """The JSON-RPC answer, sent as JSON or as one server-sent event."""
    data = [line[5:] for line in text.splitlines() if line.startswith("data:")]
    answer: dict[str, Any] = json.loads(data[0] if data else text)
    return answer["result"]


def test_the_server_info_over_http_stays_small() -> None:
    app = transport.http_app(
        server.build_server([], _client),
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=TOKEN,
    )
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        answer = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {TOKEN}"},
        )
    assert answer.status_code == 200
    info = _result(answer.text)["serverInfo"]
    assert [Icon.model_validate(icon) for icon in info["icons"]] == [server.icon()]
    assert info["icons"][0]["mimeType"] == "image/png"
    assert len(json.dumps(info, separators=(",", ":"))) < 16_000
