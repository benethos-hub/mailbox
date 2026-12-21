"""What one server knows while it runs, and how it follows a token's
rights.

The instance holds what is the same for every caller: its transport,
since when it runs, where its tools may attach files from, and the
service as its own requests last found it. What holds for one token is
the caller's (``callers``). ``Rights`` asks the service again what the
one caller's token may do, every ``MAILBOX_MCP_RIGHTS_SECONDS`` and when
a tool is refused for want of a right, and changes the tools that caller
is offered.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

import anyio

from benethos_mailbox_common.values import text

from .. import attach
from ..callers import SOON, Caller, Callers, operations_of, serving_now
from ..errors import MailboxError, forbidden, missing_right, reason, refused_token
from ..service import Me
from ..tools import TOOLS, Running, Tool, calling, client, saw
from .listeners import Listeners

# The lines of the rights keep the source they always had: the server.
logger = logging.getLogger("benethos_mailbox_mcp.server")


@dataclass(slots=True)
class Instance:
    """One server while it runs: what ``server_status`` tells of it,
    where its tools attach files from, its one caller and what follows
    that caller's rights in the fixed way, or its ``callers`` in
    pass-through, and when it last asked the service's version."""

    running: Running = field(default_factory=Running)
    allowed: attach.Allowed = field(default_factory=attach.Allowed)
    one: Caller = field(default_factory=Caller)
    rights: Rights | None = None
    callers: Callers | None = None
    looked_at: float | None = None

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
        the fixed way forgets with its one token."""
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


class Rights:
    """What the token may do, asked again while the server runs: every
    so many seconds, and at once when a tool is refused for want of a
    right. A refusal of the token counts against this address like a
    wrong token, and ten lock it, the UI's sign-in included. So a refused
    token takes every tool away but ``server_status`` and is asked for no
    more: a new one needs a restart. A user that may do nothing keeps the
    tools that need no right, ``list_accounts``. A service that
    does not answer leaves the tools as they are. Each trouble is logged
    once."""

    def __init__(self, instance: Instance, listeners: Listeners, every: float) -> None:
        self.instance, self.listeners = instance, listeners
        self.every = every
        # Once the service refused the token, and the reason last logged
        # for a service that could not be asked.
        self.refused = False
        self.trouble: str | None = None

    @property
    def caller(self) -> Caller:
        return self.instance.one

    async def follow(self) -> None:
        """Asks every ``every`` seconds, until the token is refused."""
        while not self.refused:
            await anyio.sleep(self.every)
            await self.ask()

    async def after(self, exc: MailboxError) -> None:
        """What a tool's error tells of the token's rights: a refused
        token, or a right missing, which may have been taken away. Without
        an interval it asks only at start, so a missing right asks nothing."""
        caller = self.caller
        if self.refused:
            return
        if refused_token(exc):
            await self._refuse()
        elif missing_right(exc) and self.every > 0:
            asked = caller.asked_at
            if asked is None or anyio.current_time() - asked >= SOON:
                await self.ask()

    async def look(self) -> None:
        """Asks the service's version with the token (``Instance.look``)."""
        await self.instance.look(self.caller)

    async def ask(self) -> None:
        """Serves the tools the token's rights allow now. Asks the
        service's version first."""
        caller = self.caller
        if self.refused:
            return
        caller.asked_at = anyio.current_time()
        await self.look()
        try:
            with calling(caller.client):
                me = await client().get_me()
        except MailboxError as exc:
            self.instance.saw(caller, exc)
            if refused_token(exc):
                await self._refuse()
            elif forbidden(exc):
                await self._change(always())
                if self.trouble != reason(exc):
                    logger.warning(
                        "the service answered 403 to /v1/me: no tools but server_status"
                    )
                self.trouble = reason(exc)
            else:
                self._troubled(exc)
            return
        self.instance.saw(caller)
        if self.trouble is not None:
            logger.info("mailbox-service answers again")
            self.trouble = None
        if await self._change(chosen(operations_of(me))):
            warn(me)

    async def _refuse(self) -> None:
        self.refused = True
        await self._change(always())
        logger.warning(
            "the service refused the token (HTTP 401): no tools but "
            "server_status, and no more asking. Restart with a valid token."
        )

    def _troubled(self, exc: MailboxError) -> None:
        """Logs that the service could not be asked, once per kind of
        trouble."""
        said = reason(exc)
        if said != self.trouble:
            logger.warning("could not ask what the token may do, tools kept: %s", said)
        self.trouble = said

    async def _change(self, tools: list[Tool]) -> bool:
        """Offers the tools ``tools`` and tells the clients, where they
        differ from those offered. Whether they did."""
        caller = self.caller
        before = caller.shown
        wanted = names(tools)
        if wanted == before:
            return False
        caller.shown = wanted
        told = await self.listeners.tell()
        logger.info(
            "tools changed, %s told: %s",
            text.plural(told, "client"),
            changes(before, wanted),
        )
        return True


def changes(before: tuple[str, ...], after: tuple[str, ...]) -> str:
    """The tools added and those taken away, for the log."""
    found = [f"+{name}" for name in after if name not in before]
    found += [f"-{name}" for name in before if name not in after]
    return ", ".join(found)


def warn(me: Me) -> None:
    """Where the token may read mail and send it to any address."""
    for warning in warnings_of(me):
        logger.warning("%s", warning)


def warnings_of(me: Me) -> list[str]:
    """One line per account the token can read mail in and send to any
    address from: what an injected instruction needs to carry data out."""
    return [
        f"{account.email or account.id}: this token can read mail and send it "
        "to any address. Narrow sending with a grant's recipients."
        for account in me.accounts
        if "read_and_send_anywhere" in account.warnings
    ]
