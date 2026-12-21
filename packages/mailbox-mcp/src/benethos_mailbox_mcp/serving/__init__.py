"""A running server: the MCP library's server with the tools, what one
instance knows while it runs, the clients told of a change, and the
ways it is served, over stdio or streamable HTTP."""

from __future__ import annotations

from .server import (
    CATALOGUE,
    Server,
    build_catalogue,
    build_passthrough,
    build_server,
    callers_of,
    icon,
    start,
    tools_json,
)
from .transport import (
    UnguardedError,
    hostless,
    serve_http,
    serve_stdio,
    unguarded,
)

__all__ = [
    "CATALOGUE",
    "Server",
    "UnguardedError",
    "build_catalogue",
    "build_passthrough",
    "build_server",
    "callers_of",
    "hostless",
    "icon",
    "serve_http",
    "serve_stdio",
    "start",
    "tools_json",
    "unguarded",
]
