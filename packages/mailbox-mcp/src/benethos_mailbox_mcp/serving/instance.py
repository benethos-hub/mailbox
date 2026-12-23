"""What one server knows while it runs.

The instance holds what is the same for every caller: its transport,
since when it runs, where its tools may attach files from, and the
service as its own requests last found it. What holds for one token is
the caller's (``callers``), and what follows the rights of the token
program's one token is ``rights``'.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from typing import Protocol

import anyio

from .. import attach
from ..callers import Caller, Callers, serving_now
from ..errors import MailboxError, reason
from ..tools import TOOLS, Running, Tool, calling, client, saw

logger = logging.getLogger(__name__)


class Follows(Protocol):
    """What follows the rights of the token program's one token, ``Rights``
    of ``rights``: told of a tool's error."""

    async def after(self, exc: MailboxError) -> None: ...


@dataclass(slots=True)
class Instance:
    """One server while it runs: what ``server_status`` tells of it,
    where its tools attach files from, its one caller and what follows
    that caller's rights in the token program, or its ``callers`` in
    pass-through, when it last asked the service's version, and the
    largest attachment it hands over as the file itself, None for the
    tool's own bound."""

    running: Running = field(default_factory=Running)
    allowed: attach.Allowed = field(default_factory=attach.Allowed)
    one: Caller = field(default_factory=Caller)
    rights: Follows | None = None
    callers: Callers | None = None
    looked_at: float | None = None
    as_file_bytes: int | None = None

    def allowed_for(self, caller: Caller) -> attach.Allowed:
        """Where a tool may attach a file from for ``caller``: what the
        instance allows in the token program, in pass-through and the program oauth
        the caller's addresses alone and no folder, fetched through the
        instance's transport, the caps counted per user."""
        if self.callers is None:
            return self.allowed
        return attach.Allowed(
            addresses=caller.addresses,
            transport=self.allowed.transport,
            fetches=self.allowed.fetches,
            caller=caller.counted_as,
        )

    def caller(self) -> Caller:
        """The caller of the request served now: the one the door named
        in pass-through, else the instance's one."""
        return serving_now() or self.one

    async def after(self, caller: Caller, exc: MailboxError) -> None:
        """What a tool's error tells of ``caller``'s token, to whatever
        follows the rights: its ``callers`` in the per-caller ways, else
        the ``rights`` of its one token."""
        if self.callers is not None:
            await self.callers.after(caller, exc)
        elif self.rights is not None:
            await self.rights.after(exc)

    async def look(self, caller: Caller) -> None:
        """Asks the service's version at ``/v1/health`` with ``caller``'s
        client, which names it to any valid token. A refused token leaves
        the version unknown. A failure is the answer of server_status."""
        self.looked_at = anyio.current_time()
        try:
            with calling(caller.client):
                found = await client().get_health()
        except MailboxError as exc:
            logger.debug("could not ask the service's version: %s", reason(exc))
            self.saw(caller, exc)
            return
        self.saw(caller, version=found.version)

    def saw(
        self,
        caller: Caller,
        exc: MailboxError | None = None,
        *,
        version: str | None = None,
    ) -> None:
        """After a request ``caller`` made: whether the service took its
        token is the caller's, the rest is the instance's. One caller's
        refused token leaves the service's version for the others, which
        the token program forgets with its one token."""
        seen = replace(self.running.seen, token_valid=caller.token_valid)
        mine = replace(self.running, seen=seen)
        after = saw(mine, exc, version=version)
        caller.token_valid = after.seen.token_valid
        if self.callers is not None and after.seen.version is None:
            kept = replace(after.seen, version=self.running.seen.version)
            after = replace(after, seen=kept)
        self.running = after

    def report(self, caller: Caller) -> Running:
        """What ``server_status`` tells ``caller``: the instance, with
        whether the service took the caller's token and every tool it is
        offered, server_status among them, in the order they are listed."""
        seen = replace(self.running.seen, token_valid=caller.token_valid)
        return replace(self.running, seen=seen, offered=caller.shown)


def chosen(allowed: set[str]) -> list[Tool]:
    """The tools that need none of the rights or one ``allowed``."""
    return [tool for tool in TOOLS if not tool.needs or tool.needs & allowed]


def always() -> list[Tool]:
    """The tools a server offers whatever the token may do."""
    return [tool for tool in TOOLS if tool.always]


def names(tools: list[Tool]) -> tuple[str, ...]:
    """The names of ``tools``, in their order."""
    return tuple(tool.fn.__name__ for tool in tools)
