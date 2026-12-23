"""Who a tool runs for: the caller, with the REST client of its token,
the tools it is offered and what the service said of that token.

The server keeps what holds for the whole instance apart, in
``instance``: its transport, its start, where files may be attached
from, and the service as it last saw it. Everything that holds for one
token is a caller's.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from benethos_mailbox_common.values import secret, urls

from ..service import MailboxClient, Me

# Where the door puts the caller of an HTTP request, in its ASGI scope.
IN_SCOPE = "benethos_mailbox_mcp.caller"


@dataclass(slots=True, eq=False)
class Caller:
    """One token and what the server knows of it while it runs.

    ``id`` is random and names the caller in the server's own records,
    never the token. ``client`` calls the REST API with the token.
    ``shown`` names the tools it is offered, in the order of ``TOOLS``.
    ``token_valid`` reads yes, no or unknown, as ``server_status`` tells
    it. ``user_id`` is what ``/v1/me`` answered in pass-through and the
    program oauth, ``app_id`` the connected app it named
    in the program oauth. ``addresses`` are where a tool may fetch a file to
    attach from for it, as ``/v1/me`` named them in pass-through and the
    program oauth, taken apart, and ``left_out`` how many of those named this
    server does not take. ``asked_at`` is when it was last asked what the
    token may do, ``used_at`` when it last came with a request, ``busy``
    the requests it is served now, and ``open`` its HTTP requests the
    door holds, the stream of a session among them, which runs no
    request of the protocol."""

    id: str = field(default_factory=lambda: secrets.token_hex(8))
    client: MailboxClient | None = None
    shown: tuple[str, ...] = ()
    token_valid: str = "unknown"
    user_id: str | None = None
    app_id: str | None = None
    addresses: tuple[urls.FetchAddress, ...] = ()
    left_out: int = 0
    asked_at: float | None = None
    used_at: float | None = None
    busy: int = 0
    open: int = 0

    @property
    def subject(self) -> str:
        """Who the MCP library ties a session to, and whose sessions learn
        that the tool list changed. Of a connected app: its user and app,
        so the token the app gets on renewal goes on in the session the
        last one opened. Else the random ``id``, one per token."""
        if self.user_id is None or self.app_id is None:
            return self.id
        return secret.digest(f"{self.user_id}\n{self.app_id}")

    @property
    def counted_as(self) -> str:
        """Who a cap counts it as: its user, whichever token it brings, so
        a second token or one renewed by an app is no second share. Else
        the random ``id``."""
        return self.user_id or self.id


def operations_of(me: Me) -> set[str]:
    """Every operation ``me`` may call on at least one account."""
    found = set(me.operations)
    for account in me.accounts:
        found.update(account.operations)
    return found


@dataclass(frozen=True, slots=True)
class Named:
    """The addresses ``/v1/me`` named to fetch a file from, taken apart,
    and how many it named that break a rule this server compares by."""

    addresses: tuple[urls.FetchAddress, ...] = ()
    left_out: int = 0


def addresses_of(me: Me) -> Named:
    """The addresses ``me`` names to fetch a file from."""
    found: list[urls.FetchAddress] = []
    left_out = 0
    for value in me.attach_urls:
        try:
            found.append(urls.fetch_address(value))
        except ValueError:
            left_out += 1
    return Named(tuple(found), left_out)


def of(caller: Caller | None) -> str:
    """Who ``caller`` is in a line of the log: its user in pass-through,
    its user and app in the program oauth, nothing in the token program, whose
    lines read as they always did. Never its token, nor a digest."""
    if caller is None or not caller.user_id:
        return ""
    if caller.app_id is None:
        return f" for user {caller.user_id}"
    return f" for user {caller.user_id} through app {caller.app_id}"


# The caller of the request served now, in pass-through and the program oauth.
_serving: ContextVar[Caller | None] = ContextVar("serving", default=None)


@contextmanager
def serving(caller: Caller | None) -> Iterator[None]:
    """``caller`` for the request handled inside. None leaves the one
    around it."""
    if caller is None:
        yield
        return
    token = _serving.set(caller)
    caller.busy += 1
    try:
        yield
    finally:
        caller.busy -= 1
        _serving.reset(token)


def serving_now() -> Caller | None:
    """The caller of the request handled now, if a door named one."""
    return _serving.get()
