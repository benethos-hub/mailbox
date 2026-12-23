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
from typing import Protocol

from ..contract import Action, ActionRequest, Agent
from ..errors import (
    AccountUnavailableError,
    ActionRefusedError,
    MailboxAgentError,
    MailboxRefusedError,
    MessageGoneError,
    SendGrantError,
)
from ..logbook import actions, record
from ..records import (
    DRAFTS,
    KEYWORDS,
    OWN_ROLES,
    SENDER_CHECK,
    MailMessage,
    MessageRef,
    SendRights,
)
from ..store import Store
from . import drafts
from .metrics import Metrics
from .outcomes import Outcome, Plan
from .writer import Writer

__all__ = [
    "WINDOW",
    "NotSentError",
    "Rights",
    "admissible",
    "before",
    "ensure_narrowed",
    "follow",
    "judged",
    "key",
    "plan",
    "send",
    "send_lines",
]

# How long the service answers a key with the job it made: a send whose
# answer did not come is repeated within it, never after.
WINDOW = timedelta(hours=24)
# The open sends whose job is read in one pass, the oldest first.
FOLLOWED = 20
# The states of a job that end it. A job the service no longer knows ends
# as ``gone``.
ENDS = frozenset({"sent", "failed", "unknown", "cancelled"})

_SEND = Action.SEND_FORWARD.value
_DRAFT = Action.DRAFT_FORWARD.value

# The single rights a user that sends forwards holds on each account: the
# draft, its send through the outbox, its job read, the keyword on the
# original (decided 2026-12-03).
NEEDED = frozenset({"create_draft", "send_draft", "list_outbox", "update_message"})
# What the account must keep for it: drafts, and keywords for the mark.
CAPABILITIES = frozenset({DRAFTS, KEYWORDS})


class Rights(Protocol):
    """What the check of the grant needs of the mailbox service."""

    async def sending_all(self) -> dict[str, SendRights]:
        """What the user may do to send from each account it is granted,
        asked once."""


def _granted(everything: dict[str, SendRights], account: str) -> SendRights:
    """The rights to send from ``account``: none where it is not granted."""
    return everything.get(account) or SendRights(account, frozenset(), (), frozenset())


def judged(agent: Agent, everything: dict[str, SendRights]) -> list[str]:
    """The accounts of ``agent`` whose rights are judged before a pass:
    those it works on that are granted now. One the settings name and the
    user is not granted for the moment has no rights to judge: the loop
    finds it away and goes on with the others."""
    named = agent.settings.accounts or list(everything)
    return [account for account in named if account in everything]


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
    is skipped, so no keyword says it went out. A row recorded only
    because it was held names why and is not such a send. A row older
    than schema 9 names no reason: it counts only with its draft."""
    unsettled = [
        row
        for row in store.actions(request.ref)
        if row.action == _SEND and not row.executed and row.ended is None
        if row.stage == "full" and row.held is None
        if isinstance(row.before, dict) and "draft" in row.before
    ]
    if not unsettled:
        return None
    oldest = unsettled[0]
    if now - oldest.at > WINDOW:
        store.end_unsettled(request.ref, _SEND, "unknown", stage="full")
        record(
            actions.SendEnded(
                agent=agent.label,
                message_id=request.ref.message_id,
                ended="unknown",
            )
        )
        return Outcome.SKIPPED
    job = await send(mailbox, agent, request.ref, str(oldest.before["draft"]))
    store.mark_taken(request.ref, _SEND, made=job, stage="full")
    return Outcome.PRESENT


async def ensure_narrowed(agent: Agent, mailbox: Rights, warned: set[str]) -> None:
    """Before a pass and a backfill of an agent that sends, in ``full``:
    on each account it works on, the user holds the rights a send needs,
    every grant that allows sending names its recipients, each an address
    the agent sends to and no pattern, every address the agent sends to is
    allowed by one, and every such grant names a number a day. The account
    keeps drafts and keywords. Otherwise a :class:`SendGrantError` names the
    account and what is missing, never an address: the command ends with
    exit code 2. An account not granted for the moment is left to the loop,
    see :func:`judged`. An account that cannot check a sender is said once
    per account in ``warned``: nothing is sent from it, as no mail passes."""
    allowed = agent.sends_to()
    if not allowed or agent.settings.stage != "full":
        return
    everything = await mailbox.sending_all()
    for account in judged(agent, everything):
        rights = everything[account]
        lack = lacks(rights, allowed)
        if lack:
            raise SendGrantError(f"{agent.label} may not send from {account}: {lack}")
        known = rights.capabilities
        if known is not None and SENDER_CHECK not in known and account not in warned:
            warned.add(account)
            record(actions.NoSenderCheck(agent=agent.label, account_id=account))


def lacks(rights: SendRights, allowed: frozenset[str]) -> str | None:
    """What the user lacks to send forwards from the account of ``rights``
    to the addresses ``allowed``, in words that name no address, or None."""
    missing = sorted(NEEDED - rights.operations)
    if missing:
        return f"the user lacks {', '.join(missing)}"
    if not rights.grants:
        return "no grant allows sending"
    for grant in rights.grants:
        if grant.recipients is None:
            return "a grant allows sending to anyone"
        named = {address.casefold() for address in grant.recipients}
        if any("*" in address for address in named):
            return "a grant allows a pattern of addresses"
        if not named <= allowed:
            return "a grant allows an address no rule sends to"
        if grant.max_per_day is None:
            return "a grant names no number of sends a day"
    covered = {a.casefold() for g in rights.grants for a in g.recipients or ()}
    if not allowed <= covered:
        return "an address a rule sends to is in no grant"
    known = rights.capabilities
    absent = sorted(CAPABILITIES - known) if known is not None else []
    if absent:
        return f"the account keeps no {' and no '.join(absent)}"
    return None


async def send_lines(agent: Agent, mailbox: Rights) -> list[str]:
    """What ``status`` says of an agent that sends, for each account it
    works on: whether it may send from it, the numbers a day its grants
    allow beside the agent's own, and whether the account checks a sender.
    Never an address. None for an agent that sends to nobody."""
    allowed = agent.sends_to()
    if not allowed:
        return []
    everything = await mailbox.sending_all()
    accounts = agent.settings.accounts or list(everything)
    if not accounts:
        return ["sending not checked: no account is granted"]
    own = agent.limits.drafts_per_day
    lines = []
    for account in accounts:
        rights = _granted(everything, account)
        lack = lacks(rights, allowed)
        if lack:
            lines.append(f"sending from {account}: not allowed, {lack}")
        else:
            days = " and ".join(str(g.max_per_day) for g in rights.grants)
            lines.append(
                f"sending from {account}: allowed, the grants {days} a day, "
                f"the agent {own} a day"
            )
        known = rights.capabilities
        if known is not None and SENDER_CHECK not in known:
            lines.append(
                f"sender check in {account}: none, nothing is sent: set its "
                "authserv_id in the mailbox service"
            )
    return lines


async def follow(agent: Agent, store: Store, mailbox: Writer, metrics: Metrics) -> None:
    """In each pass, the jobs of at most :data:`FOLLOWED` open sends, the
    oldest first: an end the outbox names is kept with the send, counted
    and logged, ``sent`` at INFO, any other end as a warning. A job the
    service no longer knows ends as ``gone``. A job still waiting stays
    open. A job whose read is refused, or whose account does not answer,
    stays open, and the next is read.
    When the service is away, the step ends without a word, and the pass
    goes on: the next pass asks again."""
    for found in store.open_sends(FOLLOWED):
        try:
            state = await mailbox.send_state(found.ref.account_id, found.job)
        except MessageGoneError:
            state = "gone"
        except (MailboxRefusedError, AccountUnavailableError):
            continue
        except MailboxAgentError:
            return
        if state not in ENDS and state != "gone":
            continue
        store.end_action(found.action_id, state)
        metrics.send_ended(state)
        message_id = found.ref.message_id
        if state == "sent":
            record(
                actions.Sent(agent=agent.label, message_id=message_id, job=found.job)
            )
        else:
            record(
                actions.SendEnded(
                    agent=agent.label,
                    message_id=message_id,
                    ended=state,
                    job=found.job,
                )
            )
