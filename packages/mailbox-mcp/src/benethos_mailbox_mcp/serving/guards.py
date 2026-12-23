"""The guards of the MCP server over HTTP: the binds and the hosts it
may serve on, the Host and Origin checks against DNS rebinding, and in
the token program the bearer guard, which admits callers with one shared
token, ``MAILBOX_MCP_BEARER_TOKEN``. It is not passed on: the server
calls the REST API with its own ``MAILBOX_SERVICE_TOKEN``, whose user
decides which tools exist.

What the bearer guard and the door share, the answers of a refusal
among them, lives here as well.
"""

from __future__ import annotations

import hmac
from urllib.parse import urlsplit

from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from benethos_mailbox_common.values import urls

from ..settings import Base, variable

ENV_VAR = variable("bearer_token")

# The error envelope of the REST API.
_REFUSED = b'{"error":{"code":"unauthorized","message":"bearer token required"}}'

# Binds only this machine can reach.
LOCALHOST_BINDS = urls.LOOPBACK
# This machine as a client names it: with any port, and without one on
# port 80, which no client writes.
_LOCAL = ("127.0.0.1", "localhost", "[::1]")
_PORTS = (":*", "")


class UnguardedError(ValueError):
    """An open bind without the token of the clients and the hosts they
    use: ``serve_http`` refuses it."""


def hosts_of(allowed_hosts: list[str], allowed_origins: list[str]) -> list[str]:
    """The Host values a request may carry: ``allowed_hosts`` where set,
    else the host of each http or https origin. An origin of another
    form, such as one with a wildcard scheme, or one that cannot be taken
    apart, names no host."""
    if allowed_hosts:
        return allowed_hosts
    hosts = []
    for origin in allowed_origins:
        try:
            parts = urlsplit(origin)
        except ValueError:
            continue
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
    DNS rebinding. With ``per_caller``, in pass-through and the program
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


def refusal(settings: Base, token: str | None, *, per_caller: bool) -> str | None:
    """Why a server may not serve over HTTP as ``settings`` say, else
    None: origins that name no host, on every bind, and but for a
    catalogue, which serves no working tool, an open bind without its
    guard, the ``token`` of its clients or with ``per_caller`` the door.
    The one rule of every program, asked before the service is, and of
    ``serve_http``."""
    why = hostless(settings.allowed_hosts, settings.allowed_origins)
    if why or settings.catalogue:
        return why
    return unguarded(
        settings.host,
        token,
        settings.allowed_hosts,
        settings.allowed_origins,
        per_caller=per_caller,
    )


def bearer_middleware(app: ASGIApp, token: str) -> ASGIApp:
    """``app``, answering HTTP requests without ``Authorization: Bearer
    <token>`` with 401."""
    expected = token.encode()

    async def guarded(scope: Scope, receive: Receive, send: Send) -> None:
        if await not_http(app, scope, receive, send):
            return
        provided = bearer_bytes(scope)
        # Only the token needs the constant-time comparison.
        if provided is None or not hmac.compare_digest(provided, expected):
            await unauthorized(send)
            return
        await app(scope, receive, send)

    return guarded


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
            allowed_hosts=[name + port for name in _LOCAL for port in _PORTS],
            allowed_origins=[
                f"http://{name}{port}" for name in _LOCAL for port in _PORTS
            ],
        )
    return TransportSecuritySettings(enable_dns_rebinding_protection=False)


async def not_http(app: ASGIApp, scope: Scope, receive: Receive, send: Send) -> bool:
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


def bearer_bytes(scope: Scope) -> bytes | None:
    """What follows ``Bearer`` in ``Authorization``, or None without it.
    The scheme is case-insensitive (RFC 7235) and no secret."""
    headers = dict(scope.get("headers") or [])
    scheme, _, provided = headers.get(b"authorization", b"").partition(b" ")
    if scheme.lower() != b"bearer":
        return None
    return provided.strip()


async def unauthorized(send: Send, challenge: bytes | None = None) -> None:
    # The same answer for a missing and a nearly right token, but for
    # invalid_token in the program oauth.
    await answer(
        send, 401, _REFUSED, extra=[(b"www-authenticate", challenge or b"Bearer")]
    )


async def answer(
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
