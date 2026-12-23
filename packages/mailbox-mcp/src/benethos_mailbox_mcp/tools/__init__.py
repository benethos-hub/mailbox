"""The tools of the MCP server, one module per kind: ``reading``,
``writing``, ``drafts`` and ``sending``, the kinds ``list_accounts``
reports, ``share`` among them in ``reading``, ``accounts`` for
``list_accounts`` itself, and ``status`` for ``server_status``. Each
module holds its tools and their part of ``TOOLS``, every tool.
"""

from __future__ import annotations

from . import accounts, drafts, reading, sending, status, writing
from .answered import Answer, answering
from .base import MAX_LIMIT, Tool, calling, client
from .compose import BY_URL
from .handover import UP_TO, handing_over, up_to
from .status import Running, Seen, reporting, saw, seen_at_start

TOOLS = (
    *accounts.TOOLS,
    *reading.TOOLS,
    *writing.TOOLS,
    *drafts.TOOLS,
    *sending.TOOLS,
    *status.TOOLS,
)

__all__ = [
    "BY_URL",
    "MAX_LIMIT",
    "TOOLS",
    "UP_TO",
    "Answer",
    "Running",
    "Seen",
    "Tool",
    "accounts",
    "answering",
    "calling",
    "client",
    "drafts",
    "handing_over",
    "reading",
    "reporting",
    "saw",
    "seen_at_start",
    "sending",
    "status",
    "up_to",
    "writing",
]
