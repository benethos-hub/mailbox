"""The worker loop: one pass after another, for one agent.

A pass reads the feed from the stored cursor, records each message the
agent selects for a decision as ``pending``, hands each event routed to
``observe`` to the agent at once, runs the steps of the pending messages
that are due, asks the agent on the tick what is due, and stores the
cursor last. A crash repeats work and skips no mail. A mailbox service that
is away leaves every message where it is, a gateway that is away only
those that ask a model, and the next pass waits twice as long, up to the
ceiling. A database of the state on a server that is away ends the pass
the same way. A service of another version, a state file that fails and
a database another agent took while it was away end the loop.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

from ..contract import Agent, Context, Limits
from ..errors import (
    AccountUnavailableError,
    BudgetSpentError,
    GatewayUnavailableError,
    MailboxAgentError,
    MailboxRefusedError,
    MailboxUnavailableError,
    SendGrantError,
    ServiceVersionError,
    StateFileError,
    StateUnavailableError,
    UnavailableError,
)
from ..logbook import record, worker
from ..records import MessageRef
from ..store import MessageRow, Store
from ..telemetry import NO_SPANS, Spans
from . import grants, sends
from .accounts import Accounts
from .actions import Executor
from .ahead import decide_ahead
from .alike import Embedder
from .calling import backoff, make_calls
from .feed import Feed, Upstream
from .handovers import Handing
from .metrics import Metrics
from .model import Asker
from .reader import ReadOnlyMailbox
from .steps import StepRunner
from .stuck import Stuck
from .tick import Tick

__all__ = ["BATCH", "Upstream", "Worker"]

# Pending messages one pass takes up at most, so a long queue still lets
# the cursor move and the health check see progress.
BATCH = 50


class Worker:
    """The loop of one agent over one state file."""

    def __init__(
        self,
        *,
        agent: Agent,
        store: Store,
        mailbox: Upstream,
        gateway: Asker,
        now: Callable[[], datetime],
        spans: Spans = NO_SPANS,
        handing: Handing | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        self.agent = agent
        self.settings = agent.settings
        self.store = store
        self._mailbox = mailbox
        self._now = now
        # The accounts said once to check no sender.
        self._warned: set[str] = set()
        self.metrics = Metrics(
            agent.name, agent.version, agent.settings.stage, agent.instance or ""
        )
        if handing is not None:
            handing = replace(
                handing,
                away=lambda: self.runner.gateway_away,
                answered=lambda: self.runner.watch.answered(),
            )
        self.executor = Executor(
            agent=agent,
            store=store,
            mailbox=mailbox,
            now=now,
            metrics=self.metrics,
            spans=spans,
            handing=handing,
        )
        self.runner = StepRunner(
            agent=agent,
            store=store,
            reader=ReadOnlyMailbox(mailbox),
            gateway=gateway,
            effects=self.executor,
            now=now,
            metrics=self.metrics,
            spans=spans,
            embedder=embedder,
        )
        self.stuck = Stuck(agent.settings.max_attempts)
        self.accounts = Accounts(agent.label, agent.settings, now)
        self.tick = Tick(
            agent=agent,
            executor=self.executor,
            store=store,
            now=now,
            context=self.context,
            stuck=self.stuck,
            stopping=self._stopping,
        )
        self._gateway = gateway
        self._away = 0
        # The messages still due that this pass left: they wait for the
        # gateway or for their account.
        self._waiting: set[MessageRef] = set()
        # Those that asked the gateway in vain in an earlier pass: while it
        # is away they are not even fetched.
        self._held: set[MessageRef] = set()
        self._in_pass = False
        self._stop: asyncio.Event | None = None
        self.feed = Feed(
            agent=agent,
            store=store,
            mailbox=mailbox,
            executor=self.executor,
            runner=self.runner,
            stuck=self.stuck,
            accounts=self.accounts,
            now=now,
            context=self.context,
            stopping=self._stopping,
        )
        mailbox.pause = self._pause

    @property
    def away(self) -> bool:
        """Whether the last pass found the mailbox service or the gateway
        away."""
        return self._away > 0

    def context(self) -> Context:
        """A context without the model, for observe and tick."""
        calls = make_calls(
            self.agent,
            gateway=self._gateway,
            store=self.store,
            ref=MessageRef(account_id="", message_id=""),
            now=self._now,
            limits=Limits(model_calls_per_message=0, model_calls_per_day=0),
            metrics=self.metrics,
        )
        return self.runner.context(calls)

    # -- one pass ---------------------------------------------------------------

    async def run_pass(self) -> float:
        """One pass. Answers the seconds to wait before the next.

        It asks the service for its version first, in every pass: a
        service can be replaced by another release between two passes
        without one request failing."""
        started = time.monotonic()
        self.stuck.pass_begins()
        self.accounts.begin()
        self._in_pass = True
        try:
            return await self._pass(started)
        finally:
            self._in_pass = False
            self.stuck.pass_ended()

    async def _pass(self, started: float) -> float:
        await self._mailbox.ensure_matching()
        await grants.ensure(self.agent, self._mailbox, self._warned)
        # The folders as they are now, once per pass: the owner may have
        # renamed one since the last.
        self._mailbox.forget_folders()
        await self.feed.take()
        away: UnavailableError | None = None
        try:
            await self.process_due()
            if self._only_these_wait():
                await self.tick(self._behind())
        except UnavailableError as exc:
            away = exc
        if away is None:
            away = self.runner.gateway_away
        # The forwards sent: their end, once the outbox names it.
        await sends.follow(self.agent, self.store, self._mailbox, self.metrics)
        now = self._now()
        if (reached := self.feed.settle()) is not None:
            self.store.set_cursor(reached, now, self.feed.stands_for)
        self.store.set_progress(now)
        self._purge(now)
        self._forget_ended()
        self.metrics.state(self.store, now)
        record(
            worker.PassDone(
                agent=self.agent.label,
                seconds=time.monotonic() - started,
                pending=self.store.counts()["pending"],
            )
        )
        if away is not None:
            return self._wait_after(away)
        self._away = 0
        # Whatever was asked answered, but for the accounts named: the loop
        # waits for nothing else any more.
        waits = self.accounts.away
        code = AccountUnavailableError.code
        self.store.set_waiting(f"{code}: {', '.join(waits)}" if waits else None, now)
        return self.settings.poll_seconds

    async def process_due(self) -> int:
        """Run the steps of the pending messages that are due, at most
        ``BATCH`` of them. Answers how many were taken up.

        A gateway that is away leaves each message that needs it pending,
        no attempt counted, and an account that is away each of its own.
        Neither is asked again in this pass, and the messages behind them
        that wait for nothing are taken up instead, however many wait. The
        decisions of several may be made ahead, at once
        (``decide_ahead``), the effects stay in order."""
        self.runner.watch.begin()
        if not self._in_pass:
            self.accounts.begin()
        self._waiting = set()
        now, taken = self._now(), 0
        tried: dict[MessageRef, int] = {}
        rows: list[MessageRow] = []
        try:
            while taken < BATCH and not self._stopping():
                if not rows:
                    # Those that wait may lie anywhere among the due, so
                    # they are left out by name. Each read asks for as many
                    # others as wait already: a pass over all of them reads
                    # each row a few times, however many there are.
                    page = self.store.due(now, 2 * len(self._waiting) + BATCH)
                    rows = [row for row in page if row.ref not in self._waiting]
                if not rows:
                    break
                most = BATCH - taken
                taken += await self._take_up(rows[:most], tried)
                rows = rows[most:]
            await self._ask_the_unsure()
        finally:
            self._judge(tried)
        return taken

    async def _take_up(
        self, rows: list[MessageRow], tried: dict[MessageRef, int]
    ) -> int:
        """Run the steps of ``rows``, last those an upstream left without a
        verdict in an earlier pass. Answers how many were fetched, and
        notes the attempts of each that met an upstream away in
        ``tried``."""
        rows = sorted(rows, key=lambda row: self._suspects(row.ref))
        ahead = await decide_ahead(
            self.runner,
            rows,
            self.store,
            self._now,
            skips=lambda ref: self._stopping() or self._skips(ref),
            met=self._met,
        )
        taken = 0
        for row in rows:
            ref = row.ref
            outcome = ahead.pop(ref, None)
            if self._stopping():
                break
            if outcome is None and self._skips(ref):
                self._waiting.add(ref)
                continue
            taken += 1
            error: MailboxAgentError | None = None
            try:
                await self.runner.process(ref, row.attempts, outcome)
            except (GatewayUnavailableError, AccountUnavailableError) as exc:
                error = exc
                tried[ref] = row.attempts
                self._waiting.add(ref)
                if isinstance(exc, GatewayUnavailableError):
                    self._held.add(ref)
            except MailboxUnavailableError as exc:
                if not self.stuck.at(ref):
                    raise
                self.runner.retry(ref, row.attempts)
                self.runner.failed(ref, "fetch", exc)
            else:
                self._held.discard(ref)
                self.runner.watch.cleared(ref)
                self.accounts.cleared(ref)
            # What the part ahead met was told when it was met.
            if outcome is None or (error is not None and error is not outcome.error):
                self._met(ref, error)
            self.store.set_progress(self._now())
        return taken

    async def _ask_the_unsure(self) -> None:
        """Ask an account at which one message failed, and no other was
        asked, for something else: a quiet account may have no other mail
        to tell the two apart by."""
        for account_id in self.accounts.unsure():
            with contextlib.suppress(AccountUnavailableError, MailboxRefusedError):
                await self._mailbox.reaches(account_id)
                self.accounts.answered(account_id)

    def _suspects(self, ref: MessageRef) -> bool:
        return self.runner.watch.suspects(ref) or self.accounts.suspects(ref)

    def _skips(self, ref: MessageRef) -> bool:
        """Whether ``ref`` waits without being asked for: its account does
        not answer, or it needs the gateway, which is away."""
        if self.accounts.skips(ref.account_id):
            return True
        return self.runner.gateway_away is not None and ref in self._held

    def _met(self, ref: MessageRef, error: MailboxAgentError | None) -> None:
        """Tell the upstream ``ref`` met by its error, or that its account
        answered."""
        if isinstance(error, AccountUnavailableError):
            self.accounts.failed(ref, error)
            return
        if isinstance(error, MailboxUnavailableError):
            return
        self.accounts.answered(ref.account_id)
        if isinstance(error, BudgetSpentError):
            self.runner.watch.found_away(error)
        elif isinstance(error, GatewayUnavailableError):
            self.runner.watch.failed(ref, error)

    def _judge(self, tried: dict[MessageRef, int]) -> None:
        """Count an attempt for each message that failed for itself while
        its upstream answered others. What is left waits for an upstream
        that is away, and counts nothing."""
        watch = self.runner.watch
        for ref, error in watch.verdict().items():
            self._count(ref, tried, "model", error)
        for ref, away in self.accounts.verdict().items():
            self._count(ref, tried, "fetch", away)
            self.feed.failed(ref, away)
        # Whoever asks the gateway in the rest of the pass, such as a
        # hand-over of the tick, asks it no more.
        if watch.unanswered is not None:
            watch.found_away(watch.unanswered)

    def _count(
        self,
        ref: MessageRef,
        tried: dict[MessageRef, int],
        step: str,
        error: MailboxAgentError,
    ) -> None:
        if ref in tried:
            self._waiting.discard(ref)
            self._held.discard(ref)
            self.runner.failed(ref, step, error)
            self.runner.retry(ref, tried[ref])

    async def drain(self) -> int:
        """Run the steps of the pending messages until none is due, as
        ``backfill`` and the live checks want. Answers how many were taken
        up. A gateway that is away is raised after the round that found it
        away: a message that needs it stays due with no attempt counted,
        so another round would ask it again and never end."""
        taken = 0
        while found := await self.process_due():
            taken += found
            if self.runner.gateway_away is not None:
                raise self.runner.gateway_away
        return taken

    def _only_these_wait(self) -> bool:
        """Whether every message still due waits for the gateway or for its
        account. Only then may the tick run: a reply still in the queue
        must close its item before a deadline marks it."""
        due = self.store.due(self._now(), len(self._waiting) + 1)
        return {row.ref for row in due} <= self._waiting

    def _behind(self) -> set[str]:
        """The accounts whose mail still waits for them."""
        left = {ref.account_id for ref in self.feed.left()}
        return left | set(self.accounts.away)

    def _stopping(self) -> bool:
        return self._stop is not None and self._stop.is_set()

    async def _pause(self, seconds: float) -> None:
        """Wait within a pass, for a limit of the service, with progress and
        no longer than the worker runs."""
        await self._sleep(seconds, self._stop or asyncio.Event())

    def _purge(self, now: datetime) -> None:
        days = self.settings.prompt_retention_days
        self.store.purge_calls(now - timedelta(days=days))
        self.runner.examples.purge(now)

    def _forget_ended(self) -> None:
        """Hold nothing against a message that is no longer pending: one
        may end another way than by going through, such as at a fetch."""
        watch = self.runner.watch
        noted = self._held | watch.suspected | self.accounts.suspected()
        if noted <= self._waiting:
            return
        pending = self.store.pending()
        self._held &= pending
        watch.keep(pending)
        self.accounts.keep(pending)

    def _wait_after(self, error: UnavailableError) -> float:
        """The wait after an upstream that is away, logged as such."""
        wait = self._back_off(error)
        record(worker.UpstreamAway(agent=self.agent.label, error=error, wait=wait))
        return wait

    def _back_off(self, error: MailboxAgentError) -> float:
        """Count a failed pass and answer how long to wait before the
        next, longer each time in a row. The state notes the code of the
        error, for ``status``, until a pass goes through."""
        self._away += 1
        self.metrics.step_failed(error.code)
        # A database of the state that is away keeps no note: the wait goes
        # on without it.
        with contextlib.suppress(StateUnavailableError):
            self.store.set_waiting(error.code, self._now())
        return backoff(self.settings, self._away)

    # -- backfill ---------------------------------------------------------------

    async def backfill(self, days: int, *, again: bool = False) -> int:
        """Record the messages of the last ``days`` days the agent selects,
        as if each had just been created. With ``again`` a message decided
        before is taken up anew, for a new prompt or model. Answers how
        many are pending because of it. The service is asked for its
        version first, as a pass does."""
        await self._mailbox.ensure_matching()
        await grants.ensure(self.agent, self._mailbox, self._warned)
        return await self.feed.backfill(days, again=again)

    # -- the loop ---------------------------------------------------------------

    async def run(self, stop: asyncio.Event) -> None:
        """Pass after pass until ``stop`` is set, which ends a pass after
        the message it is at: what it leaves the next start takes up."""
        self._stop = stop
        while not stop.is_set():
            try:
                wait = await self.run_pass()
            except UnavailableError as exc:
                wait = self._wait_after(exc)
            except (StateFileError, ServiceVersionError, SendGrantError):
                # Nothing goes on without the state file, against a
                # service of another version, or with a grant that lets
                # it send too widely: a pass after it would fail the
                # same way, forever.
                raise
            except MailboxAgentError as exc:
                wait = self._back_off(exc)
                record(worker.PassFailed(agent=self.agent.label, error=exc, wait=wait))
            await self._sleep(wait, stop)

    async def _sleep(self, wait: float, stop: asyncio.Event) -> None:
        """Wait ``wait`` seconds or until ``stop``, in slices of at most one
        poll interval, writing progress after each. A loop that waits long
        for its gateway is alive, and the health check must see it so."""
        left = wait
        while left > 0 and not stop.is_set():
            step = min(left, self.settings.poll_seconds)
            try:
                await asyncio.wait_for(stop.wait(), timeout=step)
            except TimeoutError:
                # A database of the state that is away takes no progress:
                # the health check then says so.
                with contextlib.suppress(StateUnavailableError):
                    self.store.set_progress(self._now())
            left -= step
