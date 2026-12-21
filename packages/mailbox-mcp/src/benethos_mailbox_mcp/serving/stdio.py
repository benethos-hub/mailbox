"""The MCP server over stdio, the client's own pipes."""

from __future__ import annotations

import logging

from mcp.server.mcpserver import MCPServer

from .guards import ENV_VAR

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.transport")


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
