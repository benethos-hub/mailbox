"""The log of the command line: the lines of mailbox-common, the
server's own at the level set, those of a library from WARNING on."""

from __future__ import annotations

import logging

from benethos_mailbox_common.log import lines

# Loggers held at WARNING whatever the level. httpx names every request
# with its URL at INFO, and a URL carries search terms and message ids.
# The client asks the service through httpx, the MCP library brings
# httpx2, its own copy under new names. The MCP library names each
# request. The client keeps this log in its files.
HELD_AT_WARNING = ("httpx", "httpcore", "httpx2", "httpcore2", "mcp")


def configure_logging(level: str) -> None:
    """The lines of the service's log (``benethos_mailbox_common.log.lines``):
    short and in colour on a terminal, else plain, a noted secret masked.
    The server's own lines at ``level``, those of a library from WARNING
    on."""
    # stderr only: on stdio, stdout carries the JSON-RPC stream.
    lines.to_stream(__package__.rpartition(".")[0], level)
    for name in HELD_AT_WARNING:
        logging.getLogger(name).setLevel(logging.WARNING)
