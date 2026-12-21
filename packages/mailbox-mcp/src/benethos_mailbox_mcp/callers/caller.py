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

from benethos_mailbox_common.values import secret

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
    it. ``user_id`` and ``operations`` are what ``/v1/me`` answered in
    pass-through and the way oauth, ``app_id`` the connected app it named
    in the way oauth. ``asked_at`` is when it was last asked what the
    token may do, and ``busy`` the requests it is served now."""

    id: str = field(default_factory=lambda: secrets.token_hex(8))
    client: MailboxClient | None = None
    shown: tuple[str, ...] = ()
    token_valid: str = "unknown"
    user_id: str | None = None
    app_id: str | None = None
    operations: frozenset[str] = frozenset()
    asked_at: float | None = None
    busy: int = 0

    @property
    def subject(self) -> str:
        """Who the MCP library ties a session to, and whose sessions learn
        that the tool list changed. Of a connected app: its user and app,
        so the token the app gets on renewal goes on in the session the
        last one opened. Else the random ``id``, one per token."""
        if self.user_id is None or self.app_id is None:
            return self.id
        return secret.digest(f"{self.user_id}\n{self.app_id}")


def operations_of(me: Me) -> set[str]:
    """Every operation ``me`` may call on at least one account."""
    found = set(me.operations)
    for account in me.accounts:
        found.update(account.operations)
    return found


def of(caller: Caller | None) -> str:
    """Who ``caller`` is in a line of the log: its user in pass-through,
    its user and app in the way oauth, nothing in the fixed way, whose
    lines read as they always did. Never its token, nor a digest."""
    if caller is None or not caller.user_id:
        return ""
    if caller.app_id is None:
        return f" for user {caller.user_id}"
    return f" for user {caller.user_id} through app {caller.app_id}"


# The caller of the request served now, in pass-through and the way oauth.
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
