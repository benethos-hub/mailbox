"""The MCP server over streamable HTTP, behind the bearer guard of the
token program or the door of the programs whose callers bring a token.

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
from ..settings import Base
from .door import caller_door
from .guards import (
    ENV_VAR,
    UnguardedError,
    bearer_middleware,
    refusal,
    transport_security,
)
from .writing import in_pieces

logger = logging.getLogger(__name__)

# Whose headers of a proxy are believed: a proxy on this machine alone.
LOCAL_PROXY = "127.0.0.1,::1"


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
    pass-through and in the program oauth (``protected``), else behind the
    guard of ``token`` where one is set. Its answers are written in
    pieces, each for so long (``writing``)."""
    app: ASGIApp = server.streamable_http_app(
        streamable_http_path=path, transport_security=security, host=host
    )
    if callers is not None:
        app = caller_door(app, callers, protected, security=security)
    elif token is not None:
        app = bearer_middleware(app, token)
    return in_pieces(app)


def run_http(app: ASGIApp, *, host: str, port: int, log_level: str) -> None:
    import uvicorn

    # No log configuration of its own: its lines go through the one of
    # the command line, with the same time.
    config: Any = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level=log_level.lower(),
        log_config=None,
        # Named always: handed None, uvicorn reads a variable of its own,
        # FORWARDED_ALLOW_IPS, that no document names. The scheme a proxy
        # names is that of the address a slash too many is redirected to.
        forwarded_allow_ips=LOCAL_PROXY,
    )
    uvicorn.Server(config).run()


def serve_http(
    server: MCPServer,
    settings: Base,
    *,
    token: str | None,
    callers: Callers | None = None,
    protected: Protected | None = None,
) -> None:
    """Over streamable HTTP as ``settings`` say, behind the door of
    ``callers`` in pass-through and in the program oauth, else behind the
    bearer guard where ``token`` is set. What may not serve so, by the
    rule of ``refusal``, raises ``UnguardedError``."""
    refused = refusal(settings, token, per_caller=callers is not None)
    if refused:
        raise UnguardedError(refused)
    host, port = settings.host, settings.port
    logger.info(
        "Starting mailbox-mcp (streamable HTTP) on http://%s:%s%s",
        host,
        port,
        settings.path,
    )
    if settings.catalogue:
        logger.info(
            "A catalogue: whoever reaches it lists the tools, none but "
            "server_status runs and no mailbox is reached."
        )
    elif callers is not None:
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
        path=settings.path,
        host=host,
        security=transport_security(
            host, settings.allowed_hosts, settings.allowed_origins
        ),
        token=token,
        callers=callers,
        protected=protected,
    )
    run_http(app, host=host, port=port, log_level=settings.log_level)
