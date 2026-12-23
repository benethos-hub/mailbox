"""The door of the MCP server over HTTP in the pass-through and the
oauth program.

In the pass-through program (``benethos-mailbox-mcp passthrough``) each
caller brings an API token of the service, and the door
(``caller_door``) lets in a token the service takes. The caller goes on
in the request's ASGI scope, and as the MCP library's user, so a session
belongs to the caller that opened it.

In the oauth program (``benethos-mailbox-mcp oauth``) each caller brings
the token an authorization server gave it. The door is the same, and
its ``401`` names the document of the protected resource (``Protected``
of ``callers``), which tells a client where to sign in (RFC 9728).
"""

from __future__ import annotations

import logging

from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.transport_security import (
    TransportSecurityMiddleware,
    TransportSecuritySettings,
)
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from ..callers import (
    IN_SCOPE,
    BusyError,
    Caller,
    Callers,
    Protected,
    TokenRefusedError,
    of,
    serve_document,
)
from ..errors import ApiError, MailboxError, reason
from .guards import answer, bearer_bytes, not_http, unauthorized
from .sessions import Sessions, opens

logger = logging.getLogger(__name__)

# The error envelope of the REST API.
_LIMITED = (
    b'{"error":{"code":"rate_limited","message":"too many requests for this token"}}'
)
_MOST_SESSIONS = (
    b'{"error":{"code":"rate_limited",'
    b'"message":"too many open sessions of this user, end one or try later"}}'
)
_AWAY = (
    b'{"error":{"code":"service_unavailable",'
    b'"message":"the token cannot be checked now, try again later"}}'
)
# The longest bearer token a caller may bring, in bytes.
MOST_TOKEN_BYTES = 512
# The seconds a caller waits when its token cannot be checked now.
_WAIT_AWAY = 5
_WAIT_BUSY = 1
# And when it has to end a session first.
_WAIT_SESSIONS = 60


def caller_door(
    app: ASGIApp,
    callers: Callers,
    protected: Protected | None = None,
    *,
    security: TransportSecuritySettings,
) -> ASGIApp:
    """``app``, letting in an HTTP request whose bearer token the service
    takes, as its caller. A request without one, or with one the service
    refused, gets 401 alike, which names where to sign in in the program
    oauth (``protected``). A token not known is asked for at the
    service: its limit is 429, a service that cannot be asked 503, each
    with Retry-After and without a word of the service's own. One more
    session than a user may keep open is 429 as well. Host and Origin
    are checked (``security``) before a token is read, so a page of
    another host cannot have the service asked."""
    checks = TransportSecurityMiddleware(security)
    told: set[str] = set()
    sessions = Sessions()

    async def door(scope: Scope, receive: Receive, send: Send) -> None:
        if await not_http(app, scope, receive, send):
            return
        if protected is not None and scope.get("path") in protected.paths:
            await serve_document(scope, send, protected)
            return
        refused = await checks.validate_request(Request(scope))
        if refused is not None:
            await refused(scope, receive, send)
            return
        token = _bearer(scope)
        challenge = (
            protected.challenge(_presented(scope)) if protected is not None else None
        )
        if token is None or callers.refused(token):
            await unauthorized(send, challenge)
            return
        caller = callers.known(token) or await _asked(
            callers, token, send, challenge, told
        )
        if caller is None:
            return
        user = caller.counted_as
        if opens(scope) and sessions.full(user):
            logger.warning("too many open sessions%s: a new one refused", of(caller))
            await answer(send, 429, _MOST_SESSIONS, wait=_WAIT_SESSIONS)
            return
        with callers.holding(caller):
            await sessions.serve(user, app, _as(scope, caller), receive, send)

    return door


async def _asked(
    callers: Callers,
    token: str,
    send: Send,
    challenge: bytes | None,
    told: set[str],
) -> Caller | None:
    """The caller of ``token`` as the service answers now, or None when
    the request was answered here. Why the service could not be asked is
    logged once for each reason in ``told``."""
    try:
        return await callers.ask(token)
    except TokenRefusedError:
        await unauthorized(send, challenge)
    except BusyError:
        await answer(send, 503, _AWAY, wait=_WAIT_BUSY)
    except ApiError as exc:
        if exc.status == 429:
            await answer(send, 429, _LIMITED, wait=exc.retry_after)
        else:
            await answer(send, 503, _AWAY, wait=_WAIT_AWAY)
    except MailboxError as exc:
        said = reason(exc)
        if said not in told:
            told.add(said)
            logger.warning("could not ask mailbox-service about a token: %s", said)
        await answer(send, 503, _AWAY, wait=_WAIT_AWAY)
    return None


def _presented(scope: Scope) -> bool:
    """Whether the request names a credential at all."""
    return any(name == b"authorization" for name, _ in scope.get("headers") or [])


def _bearer(scope: Scope) -> str | None:
    """The bearer token of the request, if it has one of printable ASCII
    and at most ``MOST_TOKEN_BYTES``."""
    provided = bearer_bytes(scope)
    if not provided:
        return None
    if len(provided) > MOST_TOKEN_BYTES:
        return None
    if any(byte < 0x21 or byte > 0x7E for byte in provided):
        return None
    return provided.decode("ascii")


def _as(scope: Scope, caller: Caller) -> Scope:
    """``scope`` with its caller, for the tools, and as the MCP library's
    user, which ties a session to the caller that opened it. The user
    holds the caller's subject, never its token."""
    who = caller.subject
    principal = AccessToken(token="", client_id=who, scopes=[], subject=who)
    return {**scope, "user": AuthenticatedUser(principal), IN_SCOPE: caller}
