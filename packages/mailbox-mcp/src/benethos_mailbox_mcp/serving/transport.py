"""The MCP server over stdio, and over HTTP (streamable HTTP) behind a
bearer guard.

The only module that imports ``uvicorn``. The SDK's own runner builds the
app and starts uvicorn in one step, which leaves nowhere to put the guard,
so the app is built here, wrapped, and served.

In the fixed way the guard admits callers with one shared token,
``MAILBOX_MCP_BEARER_TOKEN``. It is not passed on: the server calls the
REST API with its own ``MAILBOX_SERVICE_TOKEN``, whose user decides
which tools exist.

In pass-through (``MAILBOX_MCP_CALLERS=passthrough``) each caller brings
an API token of the service, and the door (``caller_door``) lets in a
token the service takes. The caller goes on in the request's ASGI scope,
and as the MCP library's user, so a session belongs to the caller that
opened it.

In the way oauth (``MAILBOX_MCP_CALLERS=oauth``) each caller brings the
token an authorization server gave it. The door is the same, and its
``401`` names the document of the protected resource (``Protected`` of
``protected.py``), which tells a client where to sign in (RFC 9728).
"""

from __future__ import annotations

import hmac
import logging
from typing import Any
from urllib.parse import urlsplit

from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver import MCPServer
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
    serve_document,
)
from ..errors import ApiError, MailboxError, reason
from ..settings import variable

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.transport")

ENV_VAR = variable("bearer_token")

# The error envelope of the REST API.
_REFUSED = b'{"error":{"code":"unauthorized","message":"bearer token required"}}'
_LIMITED = (
    b'{"error":{"code":"rate_limited","message":"too many requests for this token"}}'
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

# Binds only this machine can reach.
LOCALHOST_BINDS = frozenset({"127.0.0.1", "localhost", "::1"})


class UnguardedError(ValueError):
    """An open bind without the token of the clients and the hosts they
    use: ``serve_http`` refuses it."""


def hosts_of(allowed_hosts: list[str], allowed_origins: list[str]) -> list[str]:
    """The Host values a request may carry: ``allowed_hosts`` where set,
    else the host of each http or https origin. An origin of another
    form, such as one with a wildcard scheme, names no host."""
    if allowed_hosts:
        return allowed_hosts
    hosts = []
    for origin in allowed_origins:
        parts = urlsplit(origin)
        if parts.scheme in ("http", "https") and parts.netloc:
            hosts.append(parts.netloc)
    return hosts


def hostless(allowed_hosts: list[str], allowed_origins: list[str]) -> str | None:
    """Why origins without hosts may not be served, else None: no origin
    names a host, and the server would refuse every request. Holds on
    every bind."""
    if allowed_origins and not hosts_of(allowed_hosts, allowed_origins):
        return (
            f"{variable('allowed_origins')} names no http or https origin to "
            f"take a host from: set {variable('allowed_hosts')} as well"
        )
    return None


def unguarded(
    host: str,
    token: str | None,
    allowed_hosts: list[str],
    allowed_origins: list[str],
    *,
    per_caller: bool = False,
) -> str | None:
    """Why serving over HTTP on ``host`` may not be, else None. On an
    address other hosts reach it needs the token of its clients and the
    Host or Origin values they use. Without them anything that reaches
    the port could use every tool, and a web page could reach it through
    DNS rebinding. With ``per_caller``, in pass-through and the way
    oauth, each caller's own token is the guard, and the hosts alone are
    asked for."""
    if host in LOCALHOST_BINDS:
        return None
    named = allowed_hosts or allowed_origins
    if named and (token or per_caller):
        return None
    hosts = f"{variable('allowed_hosts')} or {variable('allowed_origins')}"
    if per_caller:
        return f"over HTTP on {host} it needs {hosts}. Bind 127.0.0.1 to run without."
    return (
        f"over HTTP on {host} it needs {variable('bearer_token')} and {hosts}. "
        "Bind 127.0.0.1 to run without them."
    )


def bearer_middleware(app: ASGIApp, token: str) -> ASGIApp:
    """``app``, answering HTTP requests without ``Authorization: Bearer
    <token>`` with 401."""
    expected = token.encode()

    async def guarded(scope: Scope, receive: Receive, send: Send) -> None:
        if await _not_http(app, scope, receive, send):
            return
        provided = _bearer_bytes(scope)
        # Only the token needs the constant-time comparison.
        if provided is None or not hmac.compare_digest(provided, expected):
            await _unauthorized(send)
            return
        await app(scope, receive, send)

    return guarded


def caller_door(
    app: ASGIApp,
    callers: Callers,
    protected: Protected | None = None,
    *,
    security: TransportSecuritySettings,
) -> ASGIApp:
    """``app``, letting in an HTTP request whose bearer token the service
    takes, as its caller. A request without one, or with one the service
    refused, gets 401 alike, which names where to sign in in the way
    oauth (``protected``). A token not known is asked for at the
    service: its limit is 429, a service that cannot be asked 503, each
    with Retry-After and without a word of the service's own. Host and
    Origin are checked (``security``) before a token is read, so a page
    of another host cannot have the service asked."""
    checks = TransportSecurityMiddleware(security)
    told: set[str] = set()

    async def door(scope: Scope, receive: Receive, send: Send) -> None:
        if await _not_http(app, scope, receive, send):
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
            await _unauthorized(send, challenge)
            return
        caller = callers.known(token) or await _asked(
            callers, token, send, challenge, told
        )
        if caller is None:
            return
        await app(_as(scope, caller), receive, send)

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
        await _unauthorized(send, challenge)
    except BusyError:
        await _answer(send, 503, _AWAY, wait=_WAIT_BUSY)
    except ApiError as exc:
        if exc.status == 429:
            await _answer(send, 429, _LIMITED, wait=exc.retry_after)
        else:
            await _answer(send, 503, _AWAY, wait=_WAIT_AWAY)
    except MailboxError as exc:
        said = reason(exc)
        if said not in told:
            told.add(said)
            logger.warning("could not ask mailbox-service about a token: %s", said)
        await _answer(send, 503, _AWAY, wait=_WAIT_AWAY)
    return None


def _presented(scope: Scope) -> bool:
    """Whether the request names a credential at all."""
    return any(name == b"authorization" for name, _ in scope.get("headers") or [])


async def _not_http(app: ASGIApp, scope: Scope, receive: Receive, send: Send) -> bool:
    """Whether ``scope`` was dealt with here: the lifespan passes, or the
    session manager never starts, and a websocket or anything else is
    closed, since nothing here speaks it."""
    if scope["type"] == "lifespan":
        await app(scope, receive, send)
        return True
    if scope["type"] != "http":
        await send({"type": f"{scope['type']}.close", "code": 1008})
        return True
    return False


def _bearer_bytes(scope: Scope) -> bytes | None:
    """What follows ``Bearer`` in ``Authorization``, or None without it.
    The scheme is case-insensitive (RFC 7235) and no secret."""
    headers = dict(scope.get("headers") or [])
    scheme, _, provided = headers.get(b"authorization", b"").partition(b" ")
    if scheme.lower() != b"bearer":
        return None
    return provided.strip()


def _bearer(scope: Scope) -> str | None:
    """The bearer token of the request, if it has one of printable ASCII
    and at most ``MOST_TOKEN_BYTES``."""
    provided = _bearer_bytes(scope)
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


async def _unauthorized(send: Send, challenge: bytes | None = None) -> None:
    # The same answer for a missing and a nearly right token, but for
    # invalid_token in the way oauth.
    await _answer(
        send, 401, _REFUSED, extra=[(b"www-authenticate", challenge or b"Bearer")]
    )


async def _answer(
    send: Send,
    status: int,
    body: bytes,
    *,
    wait: int | None = None,
    extra: list[tuple[bytes, bytes]] | None = None,
) -> None:
    headers = [(b"content-type", b"application/json"), *(extra or [])]
    if wait is not None:
        headers.append((b"retry-after", str(wait).encode()))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def transport_security(
    host: str, allowed_hosts: list[str], allowed_origins: list[str]
) -> TransportSecuritySettings:
    """Host and Origin checks against DNS rebinding. An explicit list wins:
    hosts alone admit both schemes as origins, origins alone admit their
    hosts. A loopback bind admits the loopback names. Any other bind
    without a list checks nothing, or every remote client would get 421."""
    if allowed_hosts or allowed_origins:
        origins = allowed_origins or [
            f"{scheme}://{h}" for h in allowed_hosts for scheme in ("http", "https")
        ]
        hosts = hosts_of(allowed_hosts, allowed_origins)
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=origins,
        )
    if host in LOCALHOST_BINDS:
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"],
            allowed_origins=[
                "http://127.0.0.1:*",
                "http://localhost:*",
                "http://[::1]:*",
            ],
        )
    return TransportSecuritySettings(enable_dns_rebinding_protection=False)


def http_app(
    server: MCPServer,
    *,
    path: str,
    host: str,
    security: TransportSecuritySettings,
    token: str | None,
    callers: Callers | None = None,
    protected: Protected | None = None,
) -> ASGIApp:
    """The app of ``server``: behind the door of its ``callers`` in
    pass-through and in the way oauth (``protected``), else behind the
    guard of ``token`` where one is set."""
    app: ASGIApp = server.streamable_http_app(
        streamable_http_path=path, transport_security=security, host=host
    )
    if callers is not None:
        return caller_door(app, callers, protected, security=security)
    return app if token is None else bearer_middleware(app, token)


def run_http(app: ASGIApp, *, host: str, port: int, log_level: str) -> None:
    import uvicorn

    # No log configuration of its own: its lines go through the one of
    # the command line, with the same time.
    config: Any = uvicorn.Config(
        app, host=host, port=port, log_level=log_level.lower(), log_config=None
    )
    uvicorn.Server(config).run()


def serve_stdio(server: MCPServer, token: str | None) -> None:
    """Over the client's own pipes: no port, so no ``token``."""
    if token is not None:
        logger.warning(
            "%s is set, but stdio has no port anyone could reach: the "
            "client owns this process, so the token is ignored",
            ENV_VAR,
        )
    logger.info("Starting mailbox-mcp (stdio)")
    server.run(transport="stdio")


def serve_http(
    server: MCPServer,
    *,
    host: str,
    port: int,
    path: str,
    allowed_hosts: list[str],
    allowed_origins: list[str],
    log_level: str,
    token: str | None,
    catalogue: bool = False,
    callers: Callers | None = None,
    protected: Protected | None = None,
) -> None:
    """Over streamable HTTP, behind the door of ``callers`` in
    pass-through and in the way oauth, else behind the bearer guard where
    ``token`` is set. An
    open bind without the guard raises ``UnguardedError``, but for a
    ``catalogue``, which serves no working tool. Origins that name no
    host raise it on every bind."""
    no_host = hostless(allowed_hosts, allowed_origins)
    if no_host:
        raise UnguardedError(no_host)
    refused = unguarded(
        host,
        token,
        allowed_hosts,
        allowed_origins,
        per_caller=callers is not None,
    )
    if refused and not catalogue:
        raise UnguardedError(refused)
    logger.info(
        "Starting mailbox-mcp (streamable HTTP) on http://%s:%s%s",
        host,
        port,
        path,
    )
    if callers is not None:
        logger.info(
            "Each caller brings a token of its own: requests without one "
            "the service takes get HTTP 401."
        )
    elif token is None:
        logger.warning(
            "No %s set: anything that can reach %s:%s can use every tool of "
            "this server's user. Fine for a loopback bind on your own "
            "machine, not anywhere else.",
            ENV_VAR,
            host,
            port,
        )
    else:
        logger.info("Bearer token required: requests without it get HTTP 401.")
    app = http_app(
        server,
        path=path,
        host=host,
        security=transport_security(host, allowed_hosts, allowed_origins),
        token=token,
        callers=callers,
        protected=protected,
    )
    run_http(app, host=host, port=port, log_level=log_level)
