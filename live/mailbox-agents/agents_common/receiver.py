"""A small agent of the live checks that takes a message over A2A, as the
gateway passes it on, and keeps what came: the parts of each message,
and for each link among them what fetching it gave, at once and once
more. It answers with a message of its own, or with an error when told
to refuse. It serves plain ASGI, no framework, so the check sees the body
the gateway sends as it is.

Nothing it keeps is printed whole: a check says what it found in counts,
states and markers of the invented mail, never a link.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

__all__ = ["Fetched", "Received", "Receiver", "card"]

Scope = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Fetched:
    """What fetching one link gave: the status, or -1 when it could not
    be reached, the bytes, the host it names, and the status of a second
    fetch at once."""

    status: int
    size: int
    host: str
    again: int


@dataclass(frozen=True, slots=True)
class Received:
    """One message the receiver took: the JSON-RPC method it came under,
    its message id, its parts as they came, and what each link gave."""

    method: str
    message_id: str
    parts: list[dict[str, Any]]
    fetched: list[Fetched]

    def data(self) -> dict[str, Any]:
        """The data part, in A2A 1.0 or 0.3."""
        for part in self.parts:
            if "data" in part:
                found: dict[str, Any] = part["data"]
                return found
        return {}

    def texts(self) -> list[str]:
        return [str(part["text"]) for part in self.parts if "text" in part]


def _link(part: dict[str, Any]) -> str | None:
    """The link of a file part, in A2A 1.0 (``url``) or 0.3 (``file``)."""
    if isinstance(part.get("url"), str):
        return str(part["url"])
    file = part.get("file")
    if isinstance(file, dict):
        named = file.get("uri") or file.get("url")
        return str(named) if named else None
    return None


@dataclass
class Receiver:
    """The agent behind the gateway. ``token`` is what the gateway must
    send as its static header. ``refuse`` makes it answer an error."""

    token: str
    url: str = ""
    verify: Any = True
    refuse: bool = False
    received: list[Received] = field(default_factory=list)
    refused_calls: int = 0

    async def __call__(self, scope: Scope, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        # The card is open to everyone, as A2A has it.
        if scope["method"] == "GET":
            await _answer(send, 200, card("live-receiver", self.url))
            return
        if headers.get("authorization") != f"Bearer {self.token}":
            await _answer(send, 401, {"error": "no token"})
            return
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        await _answer(send, 200, await self._took(json.loads(body)))

    async def _took(self, request: dict[str, Any]) -> dict[str, Any]:
        method = str(request.get("method", ""))
        message = request.get("params", {}).get("message", {})
        if self.refuse:
            self.refused_calls += 1
            error = {"code": -32600, "message": "this agent takes nothing"}
            return {"jsonrpc": "2.0", "id": request.get("id"), "error": error}
        parts = list(message.get("parts", []))
        fetched = [await self._fetch(link) for p in parts if (link := _link(p))]
        number = len(self.received) + 1
        self.received.append(
            Received(method, str(message.get("messageId", "")), parts, fetched)
        )
        own = f"received-{number}"
        if method == "SendMessage":
            said = {"messageId": own, "role": "ROLE_AGENT", "parts": [{"text": "ok"}]}
            return {
                "jsonrpc": "2.0",
                "id": request.get("id"),
                "result": {"message": said},
            }
        said = {
            "kind": "message",
            "messageId": own,
            "role": "agent",
            "parts": [{"kind": "text", "text": "ok"}],
        }
        return {"jsonrpc": "2.0", "id": request.get("id"), "result": said}

    async def _fetch(self, link: str) -> Fetched:
        """Fetch ``link`` at once and once more, as a receiver would that
        tries twice."""
        host = urlsplit(link).netloc
        statuses, size = [], 0
        async with httpx.AsyncClient(timeout=30, verify=self.verify) as client:
            for _ in range(2):
                try:
                    answer = await client.get(link)
                except httpx.HTTPError:
                    statuses.append(-1)
                    continue
                statuses.append(answer.status_code)
                if answer.status_code == 200 and not size:
                    size = len(answer.content)
        return Fetched(statuses[0], size, host, statuses[1])


def card(name: str, url: str) -> dict[str, Any]:
    """The agent card of the receiver at ``url``, as the gateway reads it:
    one interface over JSON-RPC in A2A 1.0."""
    return {
        "protocolVersion": "1.0",
        "name": name,
        "description": "Takes a message and keeps what came.",
        "url": url,
        "supportedInterfaces": [
            {"url": url, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
        ],
        "version": "1",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {"id": "take", "name": "take", "description": "Takes it.", "tags": ["mail"]}
        ],
    }


async def _answer(send: Any, status: int, body: dict[str, Any]) -> None:
    content = json.dumps(body).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(content)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": content})
