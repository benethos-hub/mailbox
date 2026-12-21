"""A running server: the MCP library's server with the tools, what one
instance knows while it runs, the clients told of a change, and the
ways it is served, over stdio or streamable HTTP."""

from __future__ import annotations

from .catalogue import CATALOGUE, CATALOGUE_PER_CALLER, build_catalogue, tools_json
from .guards import UnguardedError, hostless, unguarded
from .http import serve_http
from .server import (
    Server,
    build_passthrough,
    build_server,
    callers_of,
    icon,
    start,
)
from .stdio import serve_stdio

__all__ = [
    "CATALOGUE",
    "CATALOGUE_PER_CALLER",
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
