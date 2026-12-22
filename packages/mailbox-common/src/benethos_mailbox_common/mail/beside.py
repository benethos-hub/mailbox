"""Work on a long mail beside the event loop. A stranger chooses how long
a mail is, and reading ten megabytes of HTML takes seconds, in which a
program would answer nobody else."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")

# Characters of HTML read at once, in well under a tenth of a second.
LONG = 50_000


async def beside_the_loop(
    length: int, read: Callable[P, T], *args: P.args, **kwargs: P.kwargs
) -> T:
    """``read`` with its arguments, in a worker thread where it is about
    ``length`` characters of HTML and that is long."""
    if length <= LONG:
        return read(*args, **kwargs)
    return await asyncio.to_thread(read, *args, **kwargs)
