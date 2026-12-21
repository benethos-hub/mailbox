"""The three programs of the MCP server, each with its settings and its
start: ``token``, the server with its one token, ``passthrough``, each
caller with an API token of its own, and ``oauth``, each caller with
the token of a connected app."""

from __future__ import annotations

from . import oauth, passthrough, token

__all__ = ["oauth", "passthrough", "token"]
