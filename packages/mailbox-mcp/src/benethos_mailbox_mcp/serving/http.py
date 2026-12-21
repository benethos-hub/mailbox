"""The MCP server over streamable HTTP, behind the bearer guard of the
fixed way or the door of pass-through and the way oauth.

The only module that imports ``uvicorn``. The SDK's own runner builds the
app and starts uvicorn in one step, which leaves nowhere to put the guard,
so the app is built here, wrapped, and served.
"""

from __future__ import annotations

import logging
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp

from ..callers import Callers, Protected
from .door import caller_door
from .guards import (
    ENV_VAR,
    UnguardedError,
    bearer_middleware,
    hostless,
    transport_security,
    unguarded,
)

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.transport")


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
