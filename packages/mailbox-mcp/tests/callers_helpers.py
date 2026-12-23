"""A service that answers /v1/me per token, for the tests of a server
whose callers each bring their own token."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import anyio
import httpx
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_mcp.callers import Protected, Way
from benethos_mailbox_mcp.serving import guards, server
from benethos_mailbox_mcp.serving import http as http_serving

from .rights_helpers import LIST_CHANGED, ME, me_with

ALICE = "token-of-alice"  # pragma: allowlist secret
BOB = "token-of-bob"  # pragma: allowlist secret


class Service:
    """``/v1/me`` per token: an answer, a status, or no answer while
    ``down``. Counts the requests per token and the clients closed.
    ``/v1/health`` names a version to a token ``/v1/me`` takes, every other
    path answers what ``routes`` hold for it, else 404. ``calls`` keeps
    the token and the path of every request."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, dict[str, Any]]] = {
            ALICE: (200, {**ME, "user_id": "usr_alice"}),
            BOB: (200, {**me_with("share_attachment"), "user_id": "usr_bob"}),
        }
        self.asked: dict[str, int] = {}
        self.down = False
        # Every path but /v1/me unreachable as well.
        self.away = False
        self.closed = 0
        self.gate: anyio.Event | None = None
        # Tokens the gate lets through at once.
        self.ungated: set[str] = set()
        self.routes: dict[str, Any] = {}
        self.calls: list[tuple[str, str]] = []
        self.version = "0.0.0"

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        token = request.headers["authorization"].removeprefix("Bearer ")
        self.calls.append((token, request.url.path))
        if request.url.path != "/v1/me":
            if self.away:
                raise httpx.ConnectError("refused", request=request)
            return self._other(token, request.url.path)
        self.asked[token] = self.asked.get(token, 0) + 1
        if self.gate is not None and token not in self.ungated:
            await self.gate.wait()
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        status, body = self.answers.get(
            token, (401, {"error": {"code": "unauthorized", "message": "no"}})
        )
        headers = {"Retry-After": "7"} if status == 429 else {}
        return httpx.Response(status, json=body, headers=headers)

    def _other(self, token: str, path: str) -> httpx.Response:
        status, _ = self.answers.get(token, (401, {}))
        if status == 401:
            error = {"code": "unauthorized", "message": "no"}
            return httpx.Response(401, json={"error": error})
        if path == "/v1/health":
            return httpx.Response(200, json={"status": "ok", "version": self.version})
        if path in self.routes:
            return httpx.Response(200, json=self.routes[path])
        error = {"code": "not_found", "message": "no such path"}
        return httpx.Response(404, json={"error": error})

    def connect(self, token: str) -> MailboxClient:
        service = self

        class Counted(MailboxClient):
            async def aclose(self) -> None:
                service.closed += 1
                await super().aclose()

        return Counted("https://mail.test", token, transport=httpx.MockTransport(self))


FOLDERS = "/v1/accounts/acc_1/folders"
SHARE = "share_attachment"


def app_of(
    service: Service,
    every: float = 60,
    clock: Callable[[], float] = time.monotonic,
    way: Way | None = None,
    protected: Protected | None = None,
    fetching: httpx.AsyncBaseTransport | None = None,
    as_file_bytes: int | None = None,
) -> Any:
    """The app of a server whose callers bring their own token, in
    pass-through, or in the program oauth with ``way`` and ``protected``. A
    file to attach is fetched through ``fetching``, and ``as_file_bytes``
    is the largest file handed over."""
    built = server.build_passthrough(
        service.connect,
        every,
        way=way,
        clock=clock,
        fetching=fetching,
        as_file_bytes=as_file_bytes,
    )
    return http_serving.http_app(
        built,
        path="/mcp",
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=None,
        callers=server.callers_of(built),
        protected=protected,
    )


@asynccontextmanager
async def connected(url: str, token: str) -> AsyncIterator[Client]:
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(url, http_client=http)) as client:
        yield client


@asynccontextmanager
async def listening(
    url: str,
    token: str,
    received: dict[str, list[str]],
    told: anyio.Event | None = None,
) -> AsyncIterator[Client]:
    """A client of ``token`` in the legacy mode, whose stream stays open
    for the server's notices: the method of each goes into
    ``received[token]``, and ``told`` is set once its tool list changed."""

    async def handler(message: Any) -> None:
        method = getattr(getattr(message, "root", message), "method", None)
        if method is not None:
            received[token].append(method)
        if told is not None and method == LIST_CHANGED:
            told.set()

    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    connection = streamable_http_client(url, http_client=http)
    async with (
        http,
        Client(connection, mode="legacy", message_handler=handler) as client,
    ):
        yield client


async def names(client: Client) -> list[str]:
    return [tool.name for tool in (await client.list_tools()).tools]
