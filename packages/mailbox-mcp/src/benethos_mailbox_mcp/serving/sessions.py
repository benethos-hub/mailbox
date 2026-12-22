"""How many MCP sessions a user of the service keeps open at once, where
callers bring their own tokens.

The MCP library bounds the open sessions of the whole server alone, so
one caller could take them all, and every new session of another would be
answered 503. The door asks ``Sessions`` before a request opens one, and
has every request counted. A session ends as the library ends it: at its
``DELETE``, with a ``404``, or for being idle.
"""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from mcp.server.streamable_http import (
    MCP_PROTOCOL_VERSION_HEADER,
    MCP_SESSION_ID_HEADER,
)
from mcp.server.streamable_http_manager import (
    DEFAULT_SESSION_IDLE_TIMEOUT,
    HANDSHAKE_PROTOCOL_VERSIONS,
)
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The most sessions one user keeps open. Generous: a client opens one or
# two, and a user may run several.
MOST_PER_USER = 50
_REFUSED = 400
_GONE = 404


@dataclass(slots=True)
class _Session:
    """The requests a session is served now, and when the last ended."""

    busy: int = 0
    used: float = 0.0


class Sessions:
    """The sessions open, each by its user and the id the library gave
    it, or by a number of its own while its first request runs."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._open: dict[tuple[str, str], _Session] = {}
        self._numbers = itertools.count(1)

    def full(self, user: str) -> bool:
        """Whether ``user`` keeps as many open as one may. The idle ones,
        which the library ended, are forgotten first."""
        now = self._clock()
        for key, each in list(self._open.items()):
            if not each.busy and now - each.used >= DEFAULT_SESSION_IDLE_TIMEOUT:
                del self._open[key]
        return sum(1 for owner, _ in self._open if owner == user) >= MOST_PER_USER

    async def serve(
        self, user: str, app: ASGIApp, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """``app`` for one request of ``user``, its session counted. A
        request that names one this door saw nobody open is not: its id is
        whatever the caller wrote."""
        named, opening = _header(scope, MCP_SESSION_ID_HEADER), opens(scope)
        if not opening and (
            not _has_sessions(scope) or (user, named) not in self._open
        ):
            await app(scope, receive, send)
            return
        first = f"opening {next(self._numbers)}"
        key = (user, named or first)
        session = self._open.get(key) or _Session()
        session.busy += 1
        if opening:
            self._open[key] = session

        async def watched(message: Message) -> None:
            nonlocal key
            if message["type"] == "http.response.start":
                status = message["status"]
                known = self._open.pop(key, None) is not None
                if opening:
                    given = _value(message.get("headers") or [], MCP_SESSION_ID_HEADER)
                    key = (user, given or first)
                    stays = given is not None and status < _REFUSED
                elif scope.get("method") == "DELETE":
                    stays = known and status >= _REFUSED
                else:
                    stays = known and status != _GONE
                if stays:
                    self._open[key] = session
            await send(message)

        try:
            await app(scope, receive, watched)
        finally:
            session.busy -= 1
            session.used = self._clock()
            self._open.pop((user, first), None)


def opens(scope: Scope) -> bool:
    """Whether a request would open a session: it names none, in a version
    of the protocol that has them. Since 2026-07-28 a request stands
    alone."""
    return _header(scope, MCP_SESSION_ID_HEADER) is None and _has_sessions(scope)


def _has_sessions(scope: Scope) -> bool:
    """Whether a request is of a version that has sessions. The library
    heeds an id in no other."""
    version = _header(scope, MCP_PROTOCOL_VERSION_HEADER)
    return version is None or version in HANDSHAKE_PROTOCOL_VERSIONS


def _header(scope: Scope, name: str) -> str | None:
    return _value(scope.get("headers") or [], name)


def _value(headers: Iterable[tuple[bytes, bytes]], name: str) -> str | None:
    wanted = name.lower().encode("ascii")
    for key, value in headers:
        if key.lower() == wanted:
            return value.decode("latin-1")
    return None
