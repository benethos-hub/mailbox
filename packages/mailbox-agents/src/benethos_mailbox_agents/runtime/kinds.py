"""The actions the executor takes, one record each: how it is checked,
planned and taken, and how it stands among the actions of a message.
:mod:`.actions` looks the record up and keeps what holds for all of them,
the order, the recording before the taking, the outcomes and the
counting. A new action is a module of its own and one record here."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime

from ..contract import Action, ActionRequest, Agent
from ..errors import ActionRefusedError
from ..records import MailMessage
from ..store import Store
from . import drafts, handovers, keywords, moves, places, sends
from .outcomes import Outcome, Plan
from .writer import Writer

__all__ = ["KINDS", "Ground", "Kind"]


@dataclass
class Ground:
    """What the actions of one agent are taken with. ``recorded_folders``
    holds the folders of one call recorded as to be made and not made, by
    account and path: a folder or a move below one is recorded too."""

    agent: Agent
    store: Store
    mailbox: Writer
    now: Callable[[], datetime]
    handing: handovers.Handing | None
    recorded_folders: set[tuple[str, str]] = field(default_factory=set)


# Refuses an action the agent may not ask for in this form.
Admit = Callable[[Ground, ActionRequest], None]
# What to record and the target, or None when the result is there
# already. Its last argument says whether the stage takes it and it is
# not held.
Planner = Callable[[Ground, ActionRequest, MailMessage, bool], Awaitable[Plan | None]]
# What became of the action in an earlier pass, before it is taken, or
# None to take it.
Earlier = Callable[[Ground, ActionRequest], Awaitable[Outcome | None]]
# Takes the action recorded under the given row, where it does not go
# through the mailbox service.
Taker = Callable[[Ground, ActionRequest, int, MailMessage], Awaitable[Outcome]]


@dataclass(frozen=True)
class Kind:
    """One action as the executor takes it.

    ``gate``: after its refusal the rest of the message's actions are not
    taken, and after it was recorded only the rest are recorded only, so a
    keyword that says a message was moved or sent never stands without
    it. ``folders``: the folders of the account are read anew before it.
    ``present_counts``: found taken after its answer was lost, it is
    counted and logged as taken. ``take``: taken by the record itself,
    else written through the mailbox service (:mod:`.writes`)."""

    admissible: Admit
    plan: Planner
    before: Earlier | None = None
    take: Taker | None = None
    gate: bool = False
    folders: bool = False
    present_counts: bool = False


def _admit_keyword(ground: Ground, request: ActionRequest) -> None:
    keywords.admissible(ground.agent, request)


async def _plan_keyword(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return keywords.plan(request, message)


def _admit_move(ground: Ground, request: ActionRequest) -> None:
    moves.admissible(request)


async def _plan_move(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return await moves.plan(
        ground.mailbox, ground.store, request, message, ground.recorded_folders
    )


def _admit_folder(ground: Ground, request: ActionRequest) -> None:
    places.admissible_folder(request.folder)


async def _plan_folder(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return await places.plan_folder(
        ground.mailbox,
        ground.agent,
        request.ref.account_id,
        request.folder,
        ground.recorded_folders,
    )


def _admit_draft(ground: Ground, request: ActionRequest) -> None:
    drafts.admissible(ground.agent, request)


async def _plan_draft(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return drafts.plan(ground.agent, ground.store, request, message, ground.now())


async def _before_draft(ground: Ground, request: ActionRequest) -> Outcome | None:
    return await drafts.before(
        ground.agent, ground.store, ground.mailbox, request, ground.now()
    )


def _admit_send(ground: Ground, request: ActionRequest) -> None:
    sends.admissible(ground.agent, request)


async def _plan_send(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return sends.plan(ground.store, request, message, executable=allowed)


async def _before_send(ground: Ground, request: ActionRequest) -> Outcome | None:
    return await sends.before(
        ground.agent, ground.store, ground.mailbox, request, ground.now()
    )


def _admit_hand_over(ground: Ground, request: ActionRequest) -> None:
    if ground.handing is None:
        raise ActionRefusedError("the agent reaches no other agent")
    handovers.admissible(ground.agent, request)


async def _plan_hand_over(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return handovers.plan(ground.store, request, message, executable=allowed)


async def _before_hand_over(ground: Ground, request: ActionRequest) -> Outcome | None:
    handovers.before(ground.agent, ground.store, request, ground.now())
    return None


async def _hand_over(
    ground: Ground, request: ActionRequest, recorded: int, message: MailMessage
) -> Outcome:
    handing = ground.handing
    if handing is None:  # never: admissible refused it
        raise ActionRefusedError("the agent reaches no other agent")
    return await handovers.take(
        ground.agent, ground.store, handing, request, recorded, message, ground.mailbox
    )


_KEYWORD = Kind(_admit_keyword, _plan_keyword)

KINDS: dict[Action, Kind] = {
    Action.ADD_KEYWORD: _KEYWORD,
    Action.REMOVE_KEYWORD: _KEYWORD,
    Action.MOVE_TO_FOLDER: Kind(_admit_move, _plan_move, gate=True, folders=True),
    Action.CREATE_FOLDER: Kind(_admit_folder, _plan_folder, gate=True, folders=True),
    Action.DRAFT_FORWARD: Kind(_admit_draft, _plan_draft, _before_draft, gate=True),
    Action.SEND_FORWARD: Kind(
        _admit_send, _plan_send, _before_send, gate=True, present_counts=True
    ),
    # A message not handed on is marked as nothing.
    Action.HAND_OVER: Kind(
        _admit_hand_over, _plan_hand_over, _before_hand_over, _hand_over, gate=True
    ),
}
