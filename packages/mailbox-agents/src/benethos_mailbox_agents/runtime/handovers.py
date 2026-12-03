"""What the executor checks of a message handed to another agent,
``hand_over``, how it plans one, builds what goes along and calls. See
docs/mailbox-agents/concept/agent-handover.md.

Taken only when the agent declares it, on an account it works on, to a
target a rule of its
:meth:`~benethos_mailbox_agents.contract.Agent.hands_over` names, with
results such a rule names for that target, for keywords the message
carries, and in the stage ``full``.
Once per message and target: one taken, refused or ended ``unknown`` is
not asked again. The message is built here alone, from the ids of the
mail, the keywords and the results read from the state of the agents
named, never from what the mail says, so the agent that asks sees no
more of it than before.

The message goes under an id made of the agent, the account, the message
and the target, so the other agent can take it once. A call that gets no
answer ends its row ``unanswered`` and is asked again in a later pass
under the same id, at most ``MAX_ATTEMPTS`` times in all, and then ends
``unknown`` for the owner to look at. An answer that accepts ends the
action as taken, with the id the other agent named for what it made. One
that does not is kept as ``refused`` and logged with a code of ours: what
the other agent answered is never acted on and never logged.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from ..contract import Action, ActionRequest, Agent
from ..errors import ActionRefusedError, GatewayUnavailableError
from ..llm.gateway import Handed
from ..logbook import actions, record
from ..records import OWN_ROLES, MailMessage, MessageRef
from ..store import Result, Store
from .model import start_of_day
from .outcomes import Outcome, Plan

__all__ = [
    "Caller",
    "Handing",
    "NotHandedError",
    "ResultsReader",
    "admissible",
    "before",
    "message_id",
    "plan",
    "take",
    "told",
]

_HAND_OVER = Action.HAND_OVER.value
# The ends of a hand-over after which it is not asked again.
_SETTLED = frozenset({"refused", "unknown"})
UNANSWERED = "unanswered"


class Caller(Protocol):
    """What a hand-over needs of the gateway: one call over A2A."""

    async def hand_over(
        self, target: str, message_id: str, data: dict[str, Any]
    ) -> Handed:
        """Send ``data`` to ``target`` under ``message_id``."""


class ResultsReader(Protocol):
    """Where the results of the other agents are read."""

    def result(self, label: str, ref: MessageRef) -> Result:
        """What the agent or instance ``label`` decided on ``ref``."""


@dataclass(frozen=True, slots=True)
class Handing:
    """What the executor needs to hand a message on: the gateway, the
    results of the other agents, and how often a call without an answer
    is made."""

    caller: Caller
    results: ResultsReader
    attempts: int


class NotHandedError(Exception):
    """The hand-over is not taken, and no failure: an earlier one for the
    same target was refused or ended ``unknown``."""


def message_id(agent: Agent, ref: MessageRef, target: str) -> str:
    """The id of the message handed to ``target``: the same for the same
    agent, account, message and target, and nothing of them readable."""
    text = "\n".join((agent.label, ref.account_id, ref.message_id, target))
    return "agents-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:40]


def admissible(agent: Agent, request: ActionRequest) -> None:
    """Refuse a target the agent does not hand to, a result it does not
    send along to it, and a hand-over that names no keyword. Declared and
    on its account the executor checked before."""
    rules = [rule for rule in agent.hands_over() if rule.to == request.target]
    if not request.target or not rules:
        raise ActionRefusedError("a message goes only to an agent the list names")
    allowed = {label for rule in rules for label in rule.results}
    if any(label not in allowed for label in request.results):
        raise ActionRefusedError("a result goes along only where the list names it")
    if not request.matched:
        raise ActionRefusedError("a hand-over names the keywords it is for")


def plan(
    store: Store, request: ActionRequest, message: MailMessage, *, executable: bool
) -> Plan | None:
    """The hand-over as planned: the target as the argument, the results
    asked for as what was there before. None when it was taken for the
    target already. Raises :class:`NotHandedError` when an earlier one was
    refused or ended ``unknown``. Refused for a message in the drafts or
    sent mail, and for a keyword it does not carry."""
    if any(folder.role in OWN_ROLES for folder in message.folders):
        raise ActionRefusedError("no hand-over of a message in the drafts or sent mail")
    if not all(message.has_keyword(keyword) for keyword in request.matched):
        raise ActionRefusedError("the message does not carry the keyword")
    target = request.target or ""  # never empty, admissible checked it
    rows = [
        row
        for row in store.actions(request.ref)
        if row.action == _HAND_OVER and row.argument == target
    ]
    if any(row.executed for row in rows):
        return None
    if any(row.ended in _SETTLED for row in rows):
        raise NotHandedError
    before = {"results": list(request.results)}
    if not executable:
        return Plan(target, before, "")
    return Plan(target, before, target)


def before(agent: Agent, store: Store, request: ActionRequest, now: datetime) -> None:
    """For a hand-over about to be taken: one recorded in ``full`` and
    neither taken nor ended, as a crash during its call leaves it, counts
    as a call without an answer. The actions of a message are taken one
    after the other, so it is the one of this target. Refused past the
    hand-overs of the day, which count only those taken."""
    store.end_unsettled(request.ref, _HAND_OVER, UNANSWERED, stage="full")
    today = store.executed_since(_HAND_OVER, start_of_day(now))
    if today >= agent.limits.hand_overs_per_day:
        raise ActionRefusedError("the hand-overs of the day are made")


def told(request: ActionRequest, results: ResultsReader) -> dict[str, Any]:
    """The one data part handed to the other agent: the ids of the
    message, the keywords it was handed on for and each result asked for,
    told as a peer is told it, or missing with its code. Never a quote and
    nothing the mail says."""
    found = []
    for label in request.results:
        result = results.result(label, request.ref)
        if result.told is not None:
            found.append(result.told.model_dump(mode="json"))
        else:
            found.append({"agent": label, "missing": result.missing})
    return {
        "account_id": request.ref.account_id,
        "message_id": request.ref.message_id,
        "keywords": list(request.matched),
        "results": found,
    }


async def take(
    agent: Agent,
    store: Store,
    handing: Handing,
    request: ActionRequest,
    recorded: int,
) -> Outcome:
    """Call the other agent for the hand-over recorded as ``recorded``.
    Answers ``DONE`` when it accepts, ``REFUSED`` when it does not, and
    ``SKIPPED`` when the last attempt got no answer. Raises
    :class:`GatewayUnavailableError` for any attempt before it, so the
    message is asked again in a later pass."""
    target = request.target or ""  # never empty, admissible checked it
    data = told(request, handing.results)
    key = message_id(agent, request.ref, target)
    try:
        handed = await handing.caller.hand_over(target, key, data)
    except GatewayUnavailableError:
        tried = 1 + sum(
            1
            for row in store.actions(request.ref)
            if row.action == _HAND_OVER
            and row.argument == target
            and row.ended == UNANSWERED
        )
        message = request.ref.message_id
        if tried >= handing.attempts:
            store.end_action(recorded, "unknown")
            record(
                actions.HandOverEnded(
                    agent=agent.label, message_id=message, ended="unknown"
                )
            )
            return Outcome.SKIPPED
        store.end_action(recorded, UNANSWERED)
        record(
            actions.HandOverUnanswered(
                agent=agent.label,
                message_id=message,
                attempt=tried,
                attempts=handing.attempts,
            )
        )
        raise
    if handed.accepted:
        store.mark_action_executed(recorded, handed.made)
        return Outcome.DONE
    store.end_action(recorded, "refused")
    record(
        actions.HandOverEnded(
            agent=agent.label,
            message_id=request.ref.message_id,
            ended="refused",
            code=handed.refused or "",
        )
    )
    return Outcome.REFUSED
