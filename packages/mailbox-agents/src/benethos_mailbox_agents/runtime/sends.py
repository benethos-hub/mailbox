"""What the executor checks of a forward sent, ``send_forward``, how it
plans one, sends it and repeats one whose answer did not come. See
docs/mailbox-agents/concept/agent-contract.md.

Taken only when the agent declares it, on an account it works on, to
addresses its :meth:`~benethos_mailbox_agents.contract.Agent.sends_to`
names and to none other, in the stage ``full``, and only for the draft the
agent made for the message in that stage: the id of that draft, kept in
``made`` of its row, is what is sent, never another. A draft made in
``suggest``, or one the state does not know, is the owner's and is not
sent, which is no failure. Once per message: a send carried out, or one
whose end is known, is not sent again, and one that ended without a send
known leaves the message without the keyword that says it was sent. The
draft goes to the outbox of the service with a key of the agent, the
account and the draft, which the service answers with the same job for 24
hours: a send whose answer did not come is repeated with it within them,
and never after them, when it ends as ``unknown`` for the owner to look
at. A message of a refusal names no address.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from ..contract import Action, ActionRequest, Agent
from ..errors import ActionRefusedError, MailboxRefusedError, MessageGoneError
from ..logbook import actions, record
from ..records import OWN_ROLES, MailMessage, MessageRef
from ..store import Store
from . import drafts
from .outcomes import Outcome, Plan
from .writer import Writer

__all__ = ["WINDOW", "NotSentError", "admissible", "before", "key", "plan", "send"]

# How long the service answers a key with the job it made: a send whose
# answer did not come is repeated within it, never after.
WINDOW = timedelta(hours=24)

_SEND = Action.SEND_FORWARD.value
_DRAFT = Action.DRAFT_FORWARD.value


class NotSentError(Exception):
    """The send is not taken, and no failure: the draft of the message is
    not one the agent made in ``full``, so it is the owner's, or an earlier
    send of it ended without a send known. ``log`` asks for the line that
    says so, written once per pass for the first, once for good for the
    second."""

    def __init__(self, *, log: bool) -> None:
        super().__init__("the forward is not sent")
        self.log = log


def key(agent: Agent, ref: MessageRef, draft_id: str) -> str:
    """The ``Idempotency-Key`` of the send of ``draft_id``: the same for
    the same agent, account and draft, and nothing of them readable."""
    text = "\n".join((agent.label, ref.account_id, draft_id))
    return "agents-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:40]


def admissible(agent: Agent, request: ActionRequest) -> None:
    """Refuse a send to an address the agent does not send to, or in a form
    there is none of. Declared and on its account the executor checked
    before."""
    if not request.recipients:
        raise ActionRefusedError("a send names no recipient")
    allowed = agent.sends_to()
    if any(address.casefold() not in allowed for address in request.recipients):
        raise ActionRefusedError("a forward is sent only to the agent's addresses")
    if request.forward_as not in drafts.FORMS:
        raise ActionRefusedError("a forward is inline or an attachment")


def plan(
    store: Store, request: ActionRequest, message: MailMessage, *, executable: bool
) -> Plan | None:
    """The send as planned: the argument of the draft it sends, the id of
    that draft as what was there before and as the target. None when a
    send of the message was carried out already. Recorded only unless
    ``executable``, the stage ``full`` and not held. Raises
    :class:`NotSentError` when a send of it ended without being carried
    out, and when the agent made no draft of it in ``full``."""
    if any(folder.role in OWN_ROLES for folder in message.folders):
        raise ActionRefusedError("no forward of a message in the drafts or sent mail")
    rows = store.actions(request.ref)
    if any(row.action == _SEND and row.executed for row in rows):
        return None
    if any(row.action == _SEND and row.ended for row in rows):
        raise NotSentError(log=False)
    argument = drafts.argument(request)
    if not executable:
        return Plan(argument, {}, "")
    draft = next(
        (
            row
            for row in reversed(rows)
            if row.action == _DRAFT and row.executed and row.argument == argument
        ),
        None,
    )
    if draft is None or draft.stage != "full" or not draft.made:
        raise NotSentError(log=True)
    return Plan(argument, {"draft": draft.made}, draft.made)


async def send(mailbox: Writer, agent: Agent, ref: MessageRef, draft_id: str) -> str:
    """Hand the draft to the outbox with the key of the send. Answers the
    job. A draft that is gone is a refusal of the send, not a message
    gone: the message is there."""
    try:
        return await mailbox.send_draft(
            ref.account_id, draft_id, key(agent, ref, draft_id)
        )
    except MessageGoneError:
        raise MailboxRefusedError(
            "the draft to send is gone", status=404, reason="draft_gone"
        ) from None


async def before(
    agent: Agent, store: Store, mailbox: Writer, request: ActionRequest, now: datetime
) -> Outcome | None:
    """For a send about to be taken: what became of one recorded in
    ``full`` and not taken, its answer lost, when there is one. Within the
    window it is sent again with the same key, which answers its job, and
    is present. After it, it ends as ``unknown``, is not sent again, and
    is skipped, so no keyword says it went out."""
    unsettled = [
        row
        for row in store.actions(request.ref)
        if row.action == _SEND and not row.executed and row.ended is None
        if row.stage == "full"
    ]
    if not unsettled:
        return None
    oldest = unsettled[0]
    if now - oldest.at > WINDOW:
        store.end_unsettled(request.ref, _SEND, "unknown")
        record(
            actions.SendEnded(
                agent=agent.label,
                message_id=request.ref.message_id,
                ended="unknown",
            )
        )
        return Outcome.SKIPPED
    job = await send(mailbox, agent, request.ref, str(oldest.before["draft"]))
    store.mark_taken(request.ref, _SEND, made=job)
    return Outcome.PRESENT
