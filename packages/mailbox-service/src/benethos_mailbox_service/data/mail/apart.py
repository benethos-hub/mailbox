"""A long mail read in a worker thread. A mail of tens of megabytes takes
seconds to take apart, in which no other request of the service would be
answered. For an adapter on the event loop, one of a mail protocol reads
in the thread of its connection."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import anyio

T = TypeVar("T")

# Bytes read at once, in well under a tenth of a second.
LONG = 100_000


async def apart(raw: bytes, read: Callable[[bytes], T]) -> T:
    """``read`` of ``raw``, the source of a mail."""
    if len(raw) <= LONG:
        return read(raw)
    return await anyio.to_thread.run_sync(read, raw)
