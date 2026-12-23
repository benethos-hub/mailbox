"""server_status: what runs, and whether it is well. The core comes from
memory and needs no request. With ``details`` it adds the service as this
server last saw it, which the server keeps up to date (``Running``): the
tool asks no one, logs nothing and never fails."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from importlib.metadata import PackageNotFoundError, version
from typing import Annotated

from pydantic import Field

from .. import __version__
from ..errors import ApiError, ConfigurationError, MailboxError, refused_token
from ..settings import APP
from .base import Tool, ToolResult, result

NAME = APP
UNKNOWN = "unknown"
# Two spaces per level below ``details:``.
_INDENT = "  "


@dataclass(frozen=True, slots=True)
class Seen:
    """The service as this server's own requests last found it.
    ``reachable``, ``token_valid`` and ``available`` read yes, no or
    unknown: ``available`` no while the service answers that it cannot
    reach its database or its authorization server. ``checked`` is the
    ``time.monotonic()`` of the last request, None for none."""

    token_set: bool = False
    reachable: str = UNKNOWN
    checked: float | None = None
    token_valid: str = UNKNOWN
    version: str | None = None
    available: str = UNKNOWN


@dataclass(frozen=True, slots=True)
class Running:
    """What one server tells of itself: its transport, since when it
    runs, the service as it saw it and the tools it offers, this one
    among them, in the order they are listed. Where callers bring their
    own tokens, ``offered`` and ``seen.token_valid`` are those of the
    caller asking, the rest is the server's."""

    transport: str = UNKNOWN
    started: float = field(default_factory=time.monotonic)
    seen: Seen = field(default_factory=Seen)
    offered: tuple[str, ...] = ()


# What the service answers while it cannot reach its database or the
# authorization server of connected apps, and while that server fails.
_AWAY = frozenset({(503, "service_unavailable"), (502, "connect_error")})
# What the service may answer besides before it looked at the token: a
# limit on the address, or no user yet.
_BEFORE_THE_TOKEN = frozenset({429, 503})
# What a gateway answers in front of a service that is down, or the client
# for an answer it could not read: no envelope, so not the service's own
# answer. A provider's failure is the service's own 502, with its code.
_FROM_A_GATEWAY = frozenset({502, 504})


def saw(
    running: Running,
    exc: MailboxError | None = None,
    *,
    version: str | None = None,
) -> Running:
    """``running`` after a request to the service: it answered, or failed
    with ``exc``. Every request carries the token, so the answer tells
    whether the service took it. A refused token leaves the version
    unknown: the service names it to a valid token alone. A client that
    is not configured reached no one."""
    if isinstance(exc, ConfigurationError):
        return running
    if isinstance(exc, ApiError) and _not_the_service(exc):
        # Whether the service runs and takes the token is as unknown as
        # before: what was seen of it stands.
        return replace(running, seen=replace(running.seen, checked=time.monotonic()))
    seen = running.seen
    valid = seen.token_valid
    known = version or seen.version
    if exc is None or isinstance(exc, ApiError):
        reachable = "yes"
        away = isinstance(exc, ApiError) and (exc.status, exc.code) in _AWAY
        available = "no" if away else "yes"
        if exc is not None and refused_token(exc):
            valid, known = "no", None
        elif not (away or (exc is not None and exc.status in _BEFORE_THE_TOKEN)):
            valid = "yes"
    else:
        reachable, available = "no", UNKNOWN
    seen = replace(
        seen,
        reachable=reachable,
        available=available,
        token_valid=valid,
        checked=time.monotonic(),
        version=known,
    )
    return replace(running, seen=seen)


def _not_the_service(exc: ApiError) -> bool:
    return exc.status in _FROM_A_GATEWAY and exc.code == "unexpected_response"


def seen_at_start(token_set: bool, version: str | None = None) -> Seen:
    """The service as the server found it at start, asking what its
    token may do: it answered, took the token and named ``version``
    where it could be asked."""
    return saw(Running(seen=Seen(token_set=token_set)), version=version).seen


# The server whose status tool runs now, set around each call as
# ``base.calling`` sets the client.
_running: ContextVar[Running | None] = ContextVar("running", default=None)


@contextmanager
def reporting(running: Running) -> Iterator[None]:
    """``running`` for the status tool called inside."""
    token = _running.set(running)
    try:
        yield
    finally:
        _running.reset(token)


async def server_status(
    details: Annotated[
        bool,
        Field(description="Also the service as this server last saw it"),
    ] = False,
) -> ToolResult:
    """Report which server runs, from memory and without a request to
    anyone: its name and version, the transport, Python, the MCP library and
    the uptime. With `details` also the mail service as this server last saw
    it, to tell why a tool fails or is missing: whether it answered and how
    long ago, its version and whether it matches this server's, whether it
    took the token, whether it can work (no while it cannot reach its
    database or its authorization server), and the tools offered, of which
    the client may hide some."""
    running = _running.get() or Running()
    return result(answer(running, details, time.monotonic()))


def answer(running: Running, details: bool, now: float) -> str:
    """One field per line, ``key: value``, the core first."""
    lines = [f"{key}: {value}" for key, value in _core(running, now)]
    if details:
        lines += ["details:", f"{_INDENT}upstream:"]
        lines += [
            f"{_INDENT * 2}{key}: {value}" for key, value in _upstream(running, now)
        ]
    return "\n".join(lines)


def _core(running: Running, now: float) -> list[tuple[str, object]]:
    python = sys.version_info
    return [
        ("name", NAME),
        ("version", __version__),
        ("transport", running.transport),
        ("python", f"{python.major}.{python.minor}.{python.micro}"),
        ("mcp", _version_of("mcp")),
        ("uptime_seconds", _seconds(now - running.started)),
    ]


def _upstream(running: Running, now: float) -> list[tuple[str, object]]:
    seen = running.seen
    checked = "never" if seen.checked is None else _seconds(now - seen.checked)
    matches = UNKNOWN if seen.version is None else _yes(seen.version == __version__)
    return [
        ("reachable", seen.reachable),
        ("checked_seconds_ago", checked),
        ("token_set", _yes(seen.token_set)),
        ("service_version", seen.version or UNKNOWN),
        ("versions_match", matches),
        ("token_valid", seen.token_valid),
        ("available", seen.available),
        ("tools_offered", ", ".join(running.offered) or "none"),
    ]


def _version_of(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError:
        return UNKNOWN


def _seconds(span: float) -> int:
    return max(0, int(span))


def _yes(value: bool) -> str:
    return "yes" if value else "no"


TOOLS = (
    Tool(server_status, "Server status", frozenset(), open_world=False, always=True),
)
