"""The part ahead: the due messages of one round read and decided at once.

An agent that decides a message alone may have several of its due messages
brought up to their decision at the same time, at most
``model_calls_at_once``. The loop then finishes them one after the other,
in the order of the queue, so every effect stays one at a time. With the
setting at 1, or for any other agent, nothing runs ahead.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Sequence
from datetime import datetime

from ..errors import (
    AccountUnavailableError,
    MailboxAgentError,
    MailboxUnavailableError,
)
from ..records import MessageRef
from ..store import MessageRow, Store
from .steps import Outcome, StepRunner

__all__ = ["decide_ahead", "runs_ahead"]


def runs_ahead(runner: StepRunner) -> bool:
    """Whether the loop decides several messages of this agent at once."""
    agent = runner.agent
    return (
        runner.settings.model_calls_at_once > 1
        and agent.decides_alone
        and agent.asks_model()
    )


async def decide_ahead(
    runner: StepRunner,
    rows: Sequence[MessageRow],
    store: Store,
    now: Callable[[], datetime],
    *,
    skips: Callable[[MessageRef], bool],
    met: Callable[[MessageRef, MailboxAgentError | None], None],
) -> dict[MessageRef, Outcome]:
    """Read and decide ``rows`` at once, at most ``model_calls_at_once`` at
    a time. Answers the outcome of each message that got one.

    What each message met is told to ``met`` as it comes, so once the
    gateway is found away a message that has not asked yet fails at once,
    without a request, while one the rules settle goes on, and one that
    ``skips`` names, every one once the loop is to stop, is not started.
    After a mailbox service away no further
    message is started:
    the loop meets it at that message's turn as before, and a message left
    without an outcome is run there as one at a time. Progress is written
    after each outcome, for the health check. An error of the state there is
    left to the message's turn, which writes progress as well and meets it
    alone, not inside a group of the tasks."""
    if not runs_ahead(runner) or len(rows) < 2:
        return {}
    gate = asyncio.Semaphore(runner.settings.model_calls_at_once)
    found: dict[MessageRef, Outcome] = {}
    service_away = False

    async def one(ref: MessageRef, attempts: int) -> None:
        nonlocal service_away
        async with gate:
            if service_away or skips(ref):
                return
            outcome = await _read_and_decide(runner, ref, attempts)
        if outcome is None:
            return
        met(ref, outcome.error)
        if isinstance(outcome.error, MailboxUnavailableError):
            account = isinstance(outcome.error, AccountUnavailableError)
            service_away = service_away or not account
        found[ref] = outcome
        with contextlib.suppress(MailboxAgentError):
            store.set_progress(now())

    async with asyncio.TaskGroup() as group:
        for row in rows:
            group.create_task(one(row.ref, row.attempts))
    return found


async def _read_and_decide(
    runner: StepRunner, ref: MessageRef, attempts: int
) -> Outcome | None:
    """Reading and deciding in a span of the message, as ``process`` runs
    them. An error that is no error of the agents is left for the
    message's turn: it then runs as one at a time and raises it there."""
    with runner.spans.span(
        "message",
        agent=runner.agent.label,
        account_id=ref.account_id,
        message_id=ref.message_id,
        attempt=attempts + 1,
    ) as span:
        try:
            outcome = await runner.read_and_decide(ref, attempts)
        except Exception:
            return None
        span.set("state", "ahead")
        return outcome
