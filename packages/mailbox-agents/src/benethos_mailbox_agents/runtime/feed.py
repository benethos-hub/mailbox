"""What a pass takes from the change feed and from a backfill: the events
since the stored cursor, each recorded as ``pending`` or handed to the
agent to observe, and the messages of the last days, after an expired
feed or as the command ``backfill`` asks for them.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Protocol

from ..contract import Agent, Context, Reader, Route
from ..errors import (
    ChangesExpiredError,
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)
from ..logbook import feed
from ..logbook import record as logged
from ..records import MESSAGE_GONE, Event, MessageRef, SendRights
from ..store import Store
from .actions import Executor
from .readiness import accounts_of
from .steps import StepRunner
from .stuck import Stuck
from .writer import Writer

__all__ = ["BACKFILL_ROLES", "Feed", "Upstream"]

# The roles of the folders every backfill reads, whatever the agent: the
# inbox and sent mail. An agent names the folders it wants besides.
BACKFILL_ROLES = ("inbox", "sent")


class Upstream(Reader, Writer, Protocol):
    """What the loop needs of the mailbox service."""

    async def start(self, accounts: list[str] | None = None) -> str:
        """The state token of the feed as it is now."""

    async def changes(
        self, since: str, accounts: list[str] | None = None
    ) -> tuple[list[Event], str]:
        """The events since ``since``, and the state token after them."""

    async def recent(
        self, since: date, accounts: list[str] | None = None, *, roles: tuple[str, ...]
    ) -> list[MessageRef]:
        """The messages received since a day in the folders of ``roles``."""

    async def recent_in(
        self, account_id: str, folder_id: str, since: date
    ) -> list[MessageRef]:
        """The messages received since a day in one folder of one account."""

    async def accounts(self) -> tuple[str, ...]:
        """The ids of the accounts the user is granted."""

    async def ensure_matching(self) -> str:
        """The version of the service, once it matches the agents'."""

    async def sending_all(self) -> dict[str, SendRights]:
        """What the user may do to send from each account it is granted."""

    def forget_folders(self) -> None:
        """Read the folders anew when next asked."""


class Feed:
    """The feed of one agent, read from the cursor of its state."""

    def __init__(
        self,
        *,
        agent: Agent,
        store: Store,
        mailbox: Upstream,
        executor: Executor,
        runner: StepRunner,
        stuck: Stuck,
        now: Callable[[], datetime],
        context: Callable[[], Context],
    ) -> None:
        self.agent = agent
        self.settings = agent.settings
        self._store = store
        self._mailbox = mailbox
        self._executor = executor
        self._runner = runner
        self._stuck = stuck
        self._now = now
        self._context = context

    @property
    def accounts(self) -> list[str] | None:
        return self.settings.accounts or None

    async def read(self) -> tuple[str, list[Event]]:
        state = self._store.cursor()
        if state is None:
            return await self._mailbox.start(self.accounts), []
        try:
            events, fresh = await self._mailbox.changes(state, self.accounts)
        except ChangesExpiredError:
            logged(feed.Expired(agent=self.agent.label))
            fresh = await self._mailbox.start(self.accounts)
            # New messages, and skipped ones the gap may have changed, such
            # as one given a keyword an actor waits for. No other known
            # message: an update in the gap of a message the agent follows
            # is seen by observing it now.
            await self.backfill(self.settings.backfill_days, skipped=True)
            for item in self._store.open_items():
                await self.observe(item.ref)
            return fresh, []
        return fresh, events

    def record(self, events: list[Event]) -> list[MessageRef]:
        """Record what the agent decides on, answer what it observes, each
        message once in the order of the feed."""
        now = self._now()
        # A dict keeps the order and finds a message in constant time.
        observe: dict[MessageRef, None] = {}
        selected = 0
        for event in events:
            route = self._route(event)
            if route is Route.DECIDE:
                self._store.enqueue(event.ref, now)
                selected += 1
            elif route is Route.OBSERVE and event.ref not in observe:
                observe[event.ref] = None
                selected += 1
        logged(
            feed.Read(agent=self.agent.label, changes=len(events), selected=selected)
        )
        return list(observe)

    def _route(self, event: Event) -> Route | None:
        """Where the agent wants ``event``: None for a type it does not
        listen to, else what its ``select`` answers."""
        if not self.agent.listens(event.type):
            return None
        return self.agent.select(event)

    async def observe(self, ref: MessageRef) -> None:
        """Hand an updated message to the agent and take its actions. A
        message refused, before or in the middle of its actions, is logged
        and left. One gone closes its open item as ``message_gone``: no
        update of it can come any more."""
        try:
            message = await self._mailbox.message(ref)
            await self._executor(await self.agent.observe(message, self._context()))
            if self.agent.decide_again(message):
                self._store.enqueue(message.ref, self._now(), again=True)
        except (MailboxUnavailableError, MailboxRefusedError) as exc:
            # A service away is waited for, unless the message is stuck:
            # then its update is left, as a refused one is.
            if isinstance(exc, MailboxUnavailableError) and not self._stuck.at(ref):
                raise
            self._runner.failed(ref, "observe", exc)
            if isinstance(exc, MessageGoneError):
                self._store.close_item(ref, MESSAGE_GONE, self._now())
                self._runner.examples.forget(ref)

    async def backfill(
        self, days: int, *, again: bool = False, skipped: bool = False
    ) -> int:
        since = (self._now() - timedelta(days=days)).date()
        now = self._now()
        added = 0
        refs = await self._mailbox.recent(since, self.accounts, roles=BACKFILL_ROLES)
        refs += await self._in_folders(since)
        for ref in dict.fromkeys(refs):
            route = self._route(Event(type="message.created", ref=ref, at=now))
            if route is Route.DECIDE or (
                route is Route.OBSERVE and await self._waited_for(ref)
            ):
                added += self._store.enqueue(
                    ref, now, again=again, again_skipped=skipped
                )
        logged(feed.Backfilled(agent=self.agent.label, messages=added, days=days))
        return added

    async def _waited_for(self, ref: MessageRef) -> bool:
        """Whether a message the agent only observes when it arrives is to
        be decided now, as an update would have it: one that carries a
        keyword it waits for already. One gone is not."""
        try:
            message = await self._mailbox.message(ref)
        except MessageGoneError:
            return False
        return self.agent.decide_again(message)

    async def _in_folders(self, since: date) -> list[MessageRef]:
        """The messages of the folders the agent wants in a backfill besides
        those of :data:`BACKFILL_ROLES`, read already, in each account it
        works on: those the settings name, or else every account the user
        is granted, so one whose inbox and sent mail are empty is looked in
        too."""
        accounts = await accounts_of(self.settings, self._mailbox)
        refs: list[MessageRef] = []
        for account in accounts:
            folders = await self._mailbox.folders(account)
            for folder in folders.values():
                if folder.role in BACKFILL_ROLES:
                    continue
                if self.agent.backfill_folder(folder):
                    refs += await self._mailbox.recent_in(account, folder.id, since)
        return refs
