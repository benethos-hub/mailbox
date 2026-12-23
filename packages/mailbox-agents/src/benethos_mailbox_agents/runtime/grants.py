"""What the user of an agent must hold in the mailbox service before it
writes beyond a keyword or a move: the grant of an agent that sends, see
:mod:`.sends`, and the right to make a one-time link to an attachment
for an agent that hands attachments on. Checked before a pass and a
backfill in ``full``, and said by ``status``, with the accounts that
check no sender for an agent that waits for a passed check."""

from __future__ import annotations

from ..contract import Agent
from ..errors import SendGrantError
from ..records import SENDER_CHECK
from . import sends
from .sends import Rights

__all__ = ["SHARE", "asked", "ensure", "lines", "shares"]

# The single right that makes a one-time link to an attachment.
SHARE = "share_attachment"


def shares(agent: Agent) -> bool:
    """Whether a rule of the agent hands the attachments of a mail on."""
    return any("attachments" in rule.include for rule in agent.hands_over())


async def ensure(agent: Agent, mailbox: Rights, warned: set[str]) -> None:
    """Before a pass and a backfill, in ``full``: the grant of an agent
    that sends, and the right ``share_attachment`` on each account it
    works on for an agent that hands attachments on. Otherwise a
    :class:`SendGrantError` names the account and the right: the command
    ends with exit code 2. An account not granted for the moment is not
    judged, see :func:`.sends.judged`."""
    await sends.ensure_narrowed(agent, mailbox, warned)
    if not shares(agent) or agent.settings.stage != "full":
        return
    everything = await mailbox.sending_all()
    for account in sends.judged(agent, everything):
        if SHARE not in everything[account].operations:
            raise SendGrantError(
                f"{agent.label} may not hand on the attachments of {account}: "
                f"the user lacks {SHARE}"
            )


def asked(agent: Agent) -> bool:
    """Whether ``status`` asks the mailbox service about the user of
    ``agent``: it sends, hands attachments on, or waits for a passed
    sender check."""
    return bool(agent.sends_to()) or shares(agent) or agent.checks_senders()


async def lines(agent: Agent, mailbox: Rights) -> list[str]:
    """What ``status`` says of the grants of an agent: those of
    :func:`.sends.send_lines`, for an agent that waits for a passed
    sender check each account that checks none, and for an agent that
    hands attachments on, per account whether it may link them."""
    found = await sends.send_lines(agent, mailbox)
    if agent.checks_senders() and not agent.sends_to():
        found += await _unchecked(agent, mailbox)
    if not shares(agent):
        return found
    everything = await mailbox.sending_all()
    accounts = agent.settings.accounts or list(everything)
    if not accounts:
        return [*found, "attachments not checked: no account is granted"]
    for account in accounts:
        rights = everything.get(account)
        if rights is not None and SHARE in rights.operations:
            found.append(f"attachments of {account}: may be handed on")
        else:
            found.append(
                f"attachments of {account}: not handed on, the user lacks {SHARE}"
            )
    return found


async def _unchecked(agent: Agent, mailbox: Rights) -> list[str]:
    """A line for each account of ``agent`` that checks no sender: what
    waits for a passed check is recorded only there."""
    everything = await mailbox.sending_all()
    found = []
    for account in agent.settings.accounts or list(everything):
        rights = everything.get(account)
        known = None if rights is None else rights.capabilities
        if known is not None and SENDER_CHECK not in known:
            found.append(
                f"sender check in {account}: none, what waits for a passed "
                "check is recorded only: set its authserv_id in the mailbox "
                "service"
            )
    return found
