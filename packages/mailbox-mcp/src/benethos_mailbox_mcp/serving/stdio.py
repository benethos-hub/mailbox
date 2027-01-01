"""The MCP server over stdio, the client's own pipes."""

from __future__ import annotations

import logging
import os
import signal
from types import FrameType

from mcp.server.mcpserver import MCPServer

from .guards import ENV_VAR

logger = logging.getLogger(__name__)

# What a shell reports for a program ended by Ctrl+C: 128 and the signal.
INTERRUPTED = 130


def serve_stdio(server: MCPServer, token: str | None) -> None:
    """Over the client's own pipes: no port, so no ``token``."""
    if token is not None:
        logger.warning(
            "%s is set, but stdio has no port anyone could reach: the "
            "client owns this process, so the token is ignored",
            ENV_VAR,
        )
    _end_on_interrupt()
    logger.info("Starting mailbox-mcp (stdio)")
    server.run(transport="stdio")


def _end_on_interrupt() -> None:
    """Ctrl+C ends the process at once, as SIGTERM does.

    The SDK reads stdin in a thread that nothing can cancel, so a stop in
    order waits for the client's next line, and so does the end of the
    interpreter (modelcontextprotocol/python-sdk#3551). Once the SDK ends
    by itself, this can go. A process started with SIGINT ignored, as a
    shell does for one in the background, keeps ignoring it.
    """
    if signal.getsignal(signal.SIGINT) is signal.default_int_handler:
        signal.signal(signal.SIGINT, _interrupted)


def _interrupted(signum: int, frame: FrameType | None) -> None:
    logger.info("Stopped by Ctrl+C")
    os._exit(INTERRUPTED)
