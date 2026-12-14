"""A client on the protocol of 2026-07-28 over HTTP, against the server as
``--transport streamable-http`` serves it: behind its bearer guard and
its host checks, on a loopback port of its own.

That revision has no sessions and no handshake, and a client learns of a
changed tool list through ``subscriptions/listen``, a stream it opens
itself, instead of a notification on a session. The other tests connect
on the older handshake, so this one holds the newer path end to end.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import anyio
import uvicorn
from mcp.client import Client
from mcp.client.streamable_http import (
    create_mcp_http_client,
    streamable_http_client,
)

from benethos_mailbox_mcp import transport

from .rights_helpers import ME, READ, Service, following, me_with

TOKEN = "s3cret-token"  # pragma: allowlist secret
SHARE = "share_attachment"
PROTOCOL = "2026-07-28"


@contextmanager
def serving(app: Any) -> Iterator[str]:
    """``app`` under uvicorn on a free loopback port, in a thread of its
    own, and the address of its MCP endpoint."""
    listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listening.bind(("127.0.0.1", 0))
    port = listening.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, lifespan="on"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listening]}, daemon=True
    )
    thread.start()
    try:
        end = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < end, "uvicorn did not start"
            time.sleep(0.01)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(10)
        listening.close()


async def test_a_client_of_2026_07_28_lists_calls_and_listens() -> None:
    service = Service(ME)
    service.version = "0.0.0"
    app = transport.http_app(
        following(service, READ),
        path="/mcp",
        host="127.0.0.1",
        security=transport.transport_security("127.0.0.1", [], []),
        token=TOKEN,
    )
    with serving(app) as url:
        http = create_mcp_http_client(headers={"Authorization": f"Bearer {TOKEN}"})
        connection = streamable_http_client(url, http_client=http)
        async with http, Client(connection, mode=PROTOCOL) as client:
            assert client.protocol_version == PROTOCOL

            listed = await client.list_tools()
            # The list follows the token's rights: no client may keep it.
            assert (listed.ttl_ms, listed.cache_scope) == (0, "private")
            assert SHARE not in [tool.name for tool in listed.tools]

            status = await client.call_tool("server_status", {})
            assert not status.is_error
            text = "".join(getattr(part, "text", "") for part in status.content)
            lines = [line.strip() for line in text.splitlines()]
            assert "name: benethos-mailbox-mcp" in lines

            async with client.listen(tools_list_changed=True) as changes:
                service.me = me_with(SHARE)
                with anyio.fail_after(5):
                    event = await anext(aiter(changes))
            assert event is not None
            names = [tool.name for tool in (await client.list_tools()).tools]
            assert SHARE in names
