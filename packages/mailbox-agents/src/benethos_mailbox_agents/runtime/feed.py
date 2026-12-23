"""What a pass takes from the change feed and from a backfill: the events
since the stored cursor, each recorded as ``pending`` or handed to the
agent to observe, and the messages of the last days, after an expired
feed or as the command ``backfill`` asks for them.

A pass that ends early, at an upstream away or at a stop, leaves the
cursor, and the next one reads the same events again. What was observed
since that cursor is remembered, so it goes on where the last pass ended
and a message given up stays given up. The memory is the process's: after
a restart the events are observed once more.

An account that is away after an expired feed holds up the backfill of its
own mail alone: the others are taken up and the feed
is read on, while the cursor in the state file stays at the expired place
until the last account has caught up, so a restart in between loses
nothing.

An account the user is not granted for the moment is left out of the feed
without a word, and the place the service answers moves past its changes.
So the accounts are asked after each read, and one that is missing is
owed its mail in the same way.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from ..contract import Agent, Context, Reader, Route
from ..errors import (
    AccountUnavailableError,
    ChangesExpiredError,
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)
from ..logbook import feed
from ..logbook import record as logged
from ..records import MESSAGE_GONE, Event, MessageRef, SendRights
from ..store import Store
from .accounts import Accounts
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

    async def in_feed(self) -> tuple[str, ...]:
        """The ids of the accounts whose changes the feed names."""

    async def reaches(self, account_id: str) -> None:
        """Ask the provider of the account for something small, so one that
        is away raises."""

    async def ensure_matching(self) -> str:
        """The version of the service, once it matches the agents'."""

    async def sending_all(self) -> dict[str, SendRights]:
        """What the user may do to send from each account it is granted."""

    def forget_folders(self) -> None:
        """Read the folders anew when next asked."""

    # How a limit of the service on requests is waited out, in seconds.
    pause: Callable[[float], Awaitable[None]]


@dataclass(slots=True)
class _Gap:
    """What the feed cannot name any more. ``behind``: the cursor it
    expired at or left an account out behind, in the state file still.
    ``fresh``: the place the feed is read from since. ``owed``: the
    accounts whose mail of the last days is still to be taken up.
    ``followed``: the messages the agent follows, whose updates may lie in
    the gap, None until they are named."""

    behind: str
    fresh: str
    owed: set[str]
    followed: Counter[MessageRef] | None = None


def _not_granted(account_id: str) -> AccountUnavailableError:
    return AccountUnavailableError(
        "the account is not granted to the agent's user now", account_id
    )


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
        accounts: Accounts,
        now: Callable[[], datetime],
        context: Callable[[], Context],
        stopping: Callable[[], bool],
    ) -> None:
        self.agent = agent
        self.settings = agent.settings
        self._store = store
        self._mailbox = mailbox
        self._executor = executor
        self._runner = runner
        self._stuck = stuck
        self._watched = accounts
        self._now = now
        self._context = context
        self._stopping = stopping
        # What was done since the cursor the feed was last read from: how
        # many events of each message were observed, how many events were
        # logged, and what a backfill found of each message it read.
        self._cursor: str | None = None
        self._fresh: str | None = None
        self._wanted: Counter[MessageRef] = Counter()
        self._observed: Counter[MessageRef] = Counter()
        self._logged = 0
        self._found: dict[MessageRef, bool] = {}
        # How often a message failed to be observed for itself, while its
        # account answered.
        self._failed: Counter[MessageRef] = Counter()
        self._gap: _Gap | None = None
        # The accounts the feed was read for, None until the state is asked.
        self._known: frozenset[str] | None = None
        # Of the command ``backfill``: it is one pass with no later one, so
        # a mail that cannot be read is left at once, and counted.
        self._at_once = False
        self.left_out = 0

    @property
    def accounts(self) -> list[str] | None:
        return self.settings.accounts or None

    @property
    def stands_for(self) -> frozenset[str]:
        """The accounts the place :meth:`settle` answers was read for."""
        return self._known or frozenset()

    async def take(self) -> None:
        """Read the feed, record and observe what it names. What an account
        that is away or a stop leaves is observed in the next pass."""
        self._fresh, self._wanted = await self._read()
        for ref in sorted(self.left(), key=self._watched.suspects):
            if self._stopping():
                return
            if self._watched.skips(ref.account_id):
                continue
            if await self.observe(ref):
                self._observed[ref] = self._wanted[ref]
            # A long feed of updates is progress: the health check must
            # not see a loop that stands while it works them.
            self._store.set_progress(self._now())

    def left(self) -> list[MessageRef]:
        """The messages of the feed still to observe, in its order."""
        return [r for r, times in self._wanted.items() if self._observed[r] < times]

    def failed(self, ref: MessageRef, error: AccountUnavailableError) -> None:
        """``ref`` failed for itself, while its account answered for others:
        its update is given up after as many tries as any message has, a
        try a pass."""
        if ref not in self._wanted or self._observed[ref] >= self._wanted[ref]:
            return
        self._failed[ref] += 1
        if self._failed[ref] >= self.settings.max_attempts:
            del self._failed[ref]
            self._observed[ref] = self._wanted[ref]
            self._runner.failed(ref, "observe", error)

    def settle(self) -> str | None:
        """At the end of a pass: the state to store as the cursor, None
        while an event is left or an account has not caught up after an
        expired feed."""
        if self.left():
            return None
        if self._gap is not None and self._gap.owed and self._fresh is not None:
            # Everything read so far is done: only the place moves on.
            self._gap.fresh = self._fresh
            self._gap.followed = Counter()
            return None
        self._gap = None
        return self._fresh

    async def _read(self) -> tuple[str, Counter[MessageRef]]:
        """The state after the feed, and the messages to observe, each with
        how many of its events the feed holds."""
        stored = self._store.cursor()
        if stored is None:
            fresh = await self._mailbox.start(self.accounts)
            await self._left_out()
            return fresh, Counter()
        if self._gap is not None and self._gap.behind != stored:
            self._gap = None
        if self._gap is None:
            self._read_from(stored)
            try:
                events, fresh = await self._mailbox.changes(stored, self.accounts)
            except ChangesExpiredError:
                self._gap = await self._expired(stored)
            else:
                if missing := await self._left_out():
                    # Read from here on again until this read is worked.
                    self._gap = _Gap(stored, stored, set(), Counter())
                    self._owe(self._gap, missing)
                return fresh, self.record(events)
        return await self._beyond(self._gap)

    async def _left_out(self) -> frozenset[str]:
        """The accounts the feed stands for that it leaves out now: those
        the settings name, else those it named at a read before. Asked after
        the feed was read, so a right taken away in between is seen."""
        granted = frozenset(await self._mailbox.in_feed())
        if self.settings.accounts:
            self._known = frozenset(self.settings.accounts)
        else:
            if self._known is None:
                self._known = self._store.cursor_accounts()
            self._known |= granted
        return self._known - granted

    def _owe(self, gap: _Gap, missing: frozenset[str]) -> None:
        """Each account of ``missing`` is away, and owed its mail."""
        for account_id in sorted(missing - gap.owed):
            gap.owed.add(account_id)
            self._watched.gone(account_id, _not_granted(account_id))
            logged(feed.AccountLeftOut(agent=self.agent.label, account_id=account_id))

    def _read_from(self, state: str) -> None:
        """What was done since another place says nothing of this one. What
        the catch-up of an account counted and found does: it goes on
        while the feed moves."""
        if state == self._cursor:
            return
        self._cursor, self._logged = state, 0
        self._observed.clear()
        owed = self._gap.owed if self._gap is not None else set()
        self._forget(lambda ref: ref.account_id not in owed)

    def _forget(self, which: Callable[[MessageRef], bool]) -> None:
        """The tries counted and the findings of the messages of ``which``."""
        for ref in [ref for ref in self._failed if which(ref)]:
            del self._failed[ref]
        for ref in [ref for ref in self._found if which(ref)]:
            del self._found[ref]

    async def _expired(self, stored: str) -> _Gap:
        """The feed starts anew, and every account is owed its mail of the
        last days."""
        fresh = await self._mailbox.start(self.accounts)
        owed = set(await accounts_of(self.settings, self._mailbox))
        self._known = frozenset(owed)
        logged(feed.Expired(agent=self.agent.label))
        return _Gap(stored, fresh, owed)

    async def _beyond(self, gap: _Gap) -> tuple[str, Counter[MessageRef]]:
        """The accounts still owed their mail, and the feed since it was
        started anew. Of the messages known already those the agent follows
        are observed now, once: an update in the gap is seen by it."""
        self._read_from(gap.fresh)
        await self._catch_up(gap)
        if gap.followed is None:
            gap.followed = Counter(self._followed())
        try:
            events, fresh = await self._mailbox.changes(gap.fresh, self.accounts)
        except ChangesExpiredError:
            # Expired once more, an account was away for so long: the next
            # pass starts anew from there.
            self._gap = None
            return gap.fresh, gap.followed
        self._owe(gap, await self._left_out())
        return fresh, gap.followed + self.record(events)

    def _followed(self, accounts: set[str] | None = None) -> list[MessageRef]:
        """The messages the agent follows, those of ``accounts`` alone where
        they are named."""
        refs = [item.ref for item in self._store.open_items()]
        return [r for r in refs if accounts is None or r.account_id in accounts]

    async def _catch_up(self, gap: _Gap) -> None:
        """New messages of the last days of each account owed them, and
        skipped ones the gap may have changed, such as one given a keyword
        an actor waits for. An account that is away stays owed."""
        if not gap.owed:
            return
        days, added = self.settings.backfill_days, 0
        granted = await self._mailbox.in_feed()
        for account_id in sorted(gap.owed):
            if self._watched.skips(account_id):
                continue
            try:
                if account_id not in granted:
                    raise _not_granted(account_id)
                added += await self._take_up([account_id], days, skipped=True)
            except AccountUnavailableError as exc:
                self._watched.gone(account_id, exc)
                continue
            self._watched.answered(account_id)
            gap.owed.discard(account_id)
            if gap.followed is not None:
                gap.followed.update(self._followed({account_id}))
            self._told(added, days)
            added = 0

    def record(self, events: list[Event]) -> Counter[MessageRef]:
        """Record what the agent decides on, answer what it observes, each
        message once in the order of the feed, with the number of its
        events: one more than in the pass before is news of it."""
        now = self._now()
        observe: Counter[MessageRef] = Counter()
        selected = 0
        for event in events:
            route = self._route(event)
            if route is Route.DECIDE:
                self._store.enqueue(event.ref, now)
                selected += 1
            elif route is Route.OBSERVE:
                selected += event.ref not in observe
                observe[event.ref] += 1
        if not self._logged or len(events) > self._logged:
            logged(
                feed.Read(
                    agent=self.agent.label, changes=len(events), selected=selected
                )
            )
            self._logged = len(events)
        return observe

    def _route(self, event: Event) -> Route | None:
        """Where the agent wants ``event``: None for a type it does not
        listen to, else what its ``select`` answers."""
        if not self.agent.listens(event.type):
            return None
        return self.agent.select(event)

    async def observe(self, ref: MessageRef) -> bool:
        """Hand an updated message to the agent and take its actions.
        Answers whether that is done with. A message refused, before or in
        the middle of its actions, is logged and left. One gone closes its
        open item as ``message_gone``: no update of it can come any more.
        One whose account does not answer is not done with."""
        try:
            message = await self._mailbox.message(ref)
            self._watched.answered(ref.account_id)
            self._watched.cleared(ref)
            await self._executor(await self.agent.observe(message, self._context()))
            if self.agent.decide_again(message):
                self._store.enqueue(message.ref, self._now(), again=True)
        except AccountUnavailableError as exc:
            self._watched.failed(ref, exc)
            return False
        except (MailboxUnavailableError, MailboxRefusedError) as exc:
            # A service away is waited for, unless the message is stuck:
            # then its update is left, as a refused one is.
            if isinstance(exc, MailboxUnavailableError) and not self._stuck.at(ref):
                raise
            self._runner.failed(ref, "observe", exc)
            if isinstance(exc, MessageGoneError):
                self._store.close_item(ref, MESSAGE_GONE, self._now())
                self._runner.examples.forget(ref)
        return True

    async def backfill(self, days: int, *, again: bool = False) -> int:
        """The messages of the last ``days`` of every account, as the
        command ``backfill`` asks for them. Answers how many were new. One
        that cannot be read while its account answers is left, logged and
        counted in ``left_out``."""
        accounts = await accounts_of(self.settings, self._mailbox)
        self._at_once, self.left_out = True, 0
        try:
            added = await self._take_up(accounts, days, again=again)
        finally:
            self._at_once = False
        self._told(added, days)
        return added

    def _told(self, added: int, days: int) -> None:
        logged(feed.Backfilled(agent=self.agent.label, messages=added, days=days))

    async def _take_up(
        self,
        accounts: list[str],
        days: int,
        *,
        again: bool = False,
        skipped: bool = False,
    ) -> int:
        since = (self._now() - timedelta(days=days)).date()
        now = self._now()
        added = 0
        refs = await self._mailbox.recent(since, accounts, roles=BACKFILL_ROLES)
        refs += await self._in_folders(accounts, since)
        for ref in dict.fromkeys(refs):
            route = self._route(Event(type="message.created", ref=ref, at=now))
            if route is Route.DECIDE or (
                route is Route.OBSERVE and await self._waited_for(ref)
            ):
                added += self._store.enqueue(
                    ref, now, again=again, again_skipped=skipped
                )
        self._forget(lambda ref: ref.account_id in accounts)
        return added

    async def _waited_for(self, ref: MessageRef) -> bool:
        """Whether a message the agent only observes when it arrives is to
        be decided now, as an update would have it: one that carries a
        keyword it waits for already. One gone or refused is not, nor one
        the service answers no more after a few passes. What was found is
        kept until the backfill is through, however many passes that
        takes."""
        if ref in self._found:
            return self._found[ref]
        found = False
        try:
            found = self.agent.decide_again(await self._mailbox.message(ref))
        except MessageGoneError:
            # Gone since the list named it: nothing to decide, nothing to say.
            found = False
        except AccountUnavailableError as exc:
            # Its account answered for the list. Asked again in a later pass,
            # as many times as any message, and then left.
            if self._at_once:
                await self._mailbox.reaches(ref.account_id)
                self.left_out += 1
            else:
                self._failed[ref] += 1
                if self._failed[ref] < self.settings.max_attempts:
                    raise
                del self._failed[ref]
            self._runner.failed(ref, "observe", exc)
        except MailboxUnavailableError as exc:
            if self._at_once:
                await self._mailbox.ensure_matching()
                self.left_out += 1
            elif not self._stuck.at(ref):
                raise
            self._runner.failed(ref, "observe", exc)
        except MailboxRefusedError as exc:
            self._runner.failed(ref, "observe", exc)
        self._found[ref] = found
        self._store.set_progress(self._now())
        return found

    async def _in_folders(self, accounts: list[str], since: date) -> list[MessageRef]:
        """The messages of the folders the agent wants in a backfill besides
        those of :data:`BACKFILL_ROLES`, read already, in each of
        ``accounts``, so one whose inbox and sent mail are empty is looked
        in too."""
        refs: list[MessageRef] = []
        for account in accounts:
            folders = await self._mailbox.folders(account)
            for folder in folders.values():
                if folder.role in BACKFILL_ROLES:
                    continue
                if self.agent.backfill_folder(folder):
                    refs += await self._mailbox.recent_in(account, folder.id, since)
        return refs
