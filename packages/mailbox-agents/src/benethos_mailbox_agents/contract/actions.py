"""The actions an agent may ask for, how each is taken back, and what
each stage carries out. See docs/mailbox-agents/concept/agent-contract.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from ..records import MessageRef

__all__ = [
    "REVERSED_BY",
    "STAGE_ALLOWS",
    "Action",
    "ActionRequest",
    "ForwardForm",
    "HeldFor",
    "Included",
]


class Action(StrEnum):
    """The actions that exist. A new one is added to
    docs/mailbox-agents/concept/agent-contract.md first, with how it is taken back."""

    ADD_KEYWORD = "add_keyword"
    REMOVE_KEYWORD = "remove_keyword"
    MOVE_TO_FOLDER = "move_to_folder"
    CREATE_FOLDER = "create_folder"
    DRAFT_FORWARD = "draft_forward"
    SEND_FORWARD = "send_forward"
    HAND_OVER = "hand_over"


# How each action is taken back. A move is taken back by a move to the
# folder recorded before it. A folder made is taken back by the owner, as
# deleting a folder needs a right no agent has: None. So is a forward
# drafted, which lies in the owner's drafts folder. A forward sent has no
# way back by anyone: None. Neither has a message handed to another agent.
REVERSED_BY: dict[Action, Action | None] = {
    Action.ADD_KEYWORD: Action.REMOVE_KEYWORD,
    Action.REMOVE_KEYWORD: Action.ADD_KEYWORD,
    Action.MOVE_TO_FOLDER: Action.MOVE_TO_FOLDER,
    Action.CREATE_FOLDER: None,
    Action.DRAFT_FORWARD: None,
    Action.SEND_FORWARD: None,
    Action.HAND_OVER: None,
}


# The forms of a forward drafted: the message quoted with its attachments,
# or the message as a file.
ForwardForm = Literal["inline", "attachment"]

# What of the mail goes along with a message handed to another agent,
# beyond its ids and the results: its sender, subject and text, and a
# one-time link to each of its attachments.
Included = Literal["text", "attachments"]

# Why an action is recorded only: its group is held by the list, the
# sender check did not pass where a rule asks for a passed one, or the
# stage does not carry it out.
HeldFor = Literal["hold", "sender_check", "stage"]


@dataclass(frozen=True, slots=True)
class ActionRequest:
    """One action an agent asks the runtime to take.

    ``keyword`` for the keyword actions, ``folder`` for a move and for a
    folder to make: the path of the folder, ``/`` between the names. The
    runtime resolves it, refuses a move into a folder that does not exist,
    and makes only a folder the agent may make, see :meth:`Agent.may_create`.
    ``held`` asks for the action to be recorded only, as in ``shadow``,
    whatever the stage: for a group or rule its configuration holds.
    ``held_for`` says why, so the state keeps it: ``hold``,
    ``sender_check`` or ``stage``.
    ``recipients`` and ``forward_as`` for a forward drafted: the
    addresses, each one :meth:`Agent.recipients` names, and the form,
    ``inline`` or ``attachment``. A forward sent names the same: the
    runtime sends the draft it made for the message to them.
    ``target``, ``results`` and ``matched`` for a message handed to
    another agent: the id of that agent at the gateway, one
    :meth:`Agent.hands_over` names, the labels of the agents whose results
    go along, each one a rule of it names for that agent, and the
    keywords of the message that made the agent hand it on. ``include``
    what of the mail goes along beyond them, only what a rule names for
    that agent.
    """

    action: Action
    ref: MessageRef
    keyword: str | None = None
    folder: str | None = None
    why: str = field(default="", compare=False)
    held: bool = False
    held_for: HeldFor | None = field(default=None, compare=False)
    recipients: tuple[str, ...] = ()
    forward_as: ForwardForm | None = None
    target: str | None = None
    results: tuple[str, ...] = ()
    matched: tuple[str, ...] = ()
    include: tuple[Included, ...] = ()


# What each stage carries out. The rest is recorded only. A forward sent
# and a message handed to another agent are carried out in ``full`` alone.
STAGE_ALLOWS: dict[str, frozenset[Action]] = {
    "shadow": frozenset(),
    # What the owner sees and takes back in one step: a keyword, a forward
    # in the drafts folder.
    "suggest": frozenset(
        {Action.ADD_KEYWORD, Action.REMOVE_KEYWORD, Action.DRAFT_FORWARD}
    ),
    "full": frozenset(Action),
}
