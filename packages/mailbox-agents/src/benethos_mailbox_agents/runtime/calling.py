"""What the step runner, the command classify and the evaluation share:
the model calls of one attempt and the context an agent is handed, the
decision with its evidence checked, and the wait after a failed try.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from pydantic import ValidationError

from benethos_mailbox_common.values import pauses

from ..contract import NO_ALIKE, Agent, Alike, Context, Items, Limits, Reader
from ..llm.evidence import check
from ..records import Decision, MailMessage, MessageRef
from ..settings import Settings
from ..store import Store
from .items import StoredItems
from .metrics import Metrics
from .model import Asker, Calls, InFlight

__all__ = [
    "backoff",
    "decide_checked",
    "make_calls",
    "make_context",
    "stored_decision",
]


def backoff(settings: Settings, attempts: int) -> float:
    """Seconds to wait after ``attempts`` failed tries: twice as long each
    time, from the poll interval up to the ceiling."""
    return pauses.doubled(
        settings.poll_seconds, attempts, settings.backoff_ceiling_seconds
    )


def make_calls(
    agent: Agent,
    *,
    gateway: Asker,
    store: Store,
    ref: MessageRef,
    now: Callable[[], datetime],
    retention_days: int = 0,
    limits: Limits | None = None,
    metrics: Metrics | None = None,
    in_flight: InFlight | None = None,
) -> Calls:
    """The model calls of one attempt at one message, counted against the
    agent's limits unless others are named. ``in_flight`` counts the calls
    under way that the daily limit counts beside the stored ones."""
    return Calls(
        gateway=gateway,
        store=store,
        ref=ref,
        limits=limits or agent.limits,
        prompt_version=agent.prompt_version,
        retention_days=retention_days,
        now=now,
        metrics=metrics,
        in_flight=in_flight,
    )


def make_context(
    *,
    calls: Calls,
    reader: Reader,
    store: Store,
    now: Callable[[], datetime],
    items: Items | None = None,
    alike: Alike = NO_ALIKE,
) -> Context:
    """The context an agent is handed, its open items over ``store``
    unless others are named, no earlier decision alike unless named."""
    return Context(
        model=calls,
        reader=reader,
        items=items or StoredItems(store, now),
        now=now,
        alike=alike,
    )


def stored_decision(
    agent: Agent, store: Store, message: MailMessage, alias: str
) -> Decision | None:
    """The decision stored for ``message`` under the prompt version of the
    agent and the model ``alias``, as it is for the message now: the one
    rule for the worker and for a peer that asks. One stored in a shape
    this version does not read counts as none, so it is decided anew."""
    stored = store.step(message.ref, "decision", agent.prompt_version, alias)
    if stored is None:
        return None
    try:
        kept = Decision.model_validate(stored.result)
    except ValidationError:
        return None
    return agent.refresh(kept, message)


async def decide_checked(
    agent: Agent, message: MailMessage, context: Context, calls: Calls
) -> Decision:
    """The agent's decision, its evidence checked when the model made it:
    the same in operation and in the evaluation."""
    decided = await agent.decide(message, context)
    if decided.source == "model":
        decided = check(decided, calls.evidence)
    return decided
