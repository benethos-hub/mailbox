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
# Takes the action through the mailbox service. Answers the id of what it
# made: the draft of a forward drafted, the job of a forward sent.
Write = Callable[[Ground, ActionRequest, str], Awaitable[str | None]]
# After a write whose answer did not come: the id of what the action
# made, if any, and whether its result is there now.
Reached = Callable[[Ground, ActionRequest, str], Awaitable[tuple[str | None, bool]]]


@dataclass(frozen=True)
class Kind:
    """One action as the executor takes it.

    ``gate``: after its refusal the rest of the message's actions are not
    taken, and after it was recorded only the rest are recorded only, so a
    keyword that says a message was moved or sent never stands without
    it. ``folders``: the folders of the account are read anew before it.
    ``present_counts``: found taken after its answer was lost, it is
    counted and logged as taken. ``take``: taken by the record itself.
    Else ``write`` takes it through the mailbox service, and ``reached``
    looks whether its result is there after a write whose answer did not
    come. ``records_folder``: recorded and not taken, later actions of
    the call below its folder are recorded too."""

    admissible: Admit
    plan: Planner
    before: Earlier | None = None
    take: Taker | None = None
    gate: bool = False
    folders: bool = False
    present_counts: bool = False
    write: Write | None = None
    reached: Reached | None = None
    records_folder: bool = False


def _admit_keyword(ground: Ground, request: ActionRequest) -> None:
    keywords.admissible(ground.agent, request)


async def _plan_keyword(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return keywords.plan(request, message)


async def _write_add_keyword(
    ground: Ground, request: ActionRequest, target: str
) -> str | None:
    await ground.mailbox.add_keyword(request.ref, target)
    return None


async def _reached_add_keyword(
    ground: Ground, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    message = await ground.mailbox.message(request.ref)
    return None, message.has_keyword(target)


async def _write_remove_keyword(
    ground: Ground, request: ActionRequest, target: str
) -> str | None:
    await ground.mailbox.remove_keyword(request.ref, target)
    return None


async def _reached_remove_keyword(
    ground: Ground, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    message = await ground.mailbox.message(request.ref)
    return None, not message.has_keyword(target)


def _admit_move(ground: Ground, request: ActionRequest) -> None:
    moves.admissible(request)


async def _plan_move(
    ground: Ground, request: ActionRequest, message: MailMessage, allowed: bool
) -> Plan | None:
    return await moves.plan(
        ground.mailbox, ground.store, request, message, ground.recorded_folders
    )


async def _write_move(
    ground: Ground, request: ActionRequest, target: str
) -> str | None:
    await ground.mailbox.move(request.ref, target)
    return None


async def _reached_move(
    ground: Ground, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    message = await ground.mailbox.message(request.ref)
    return None, [f.id for f in message.folders] == [target]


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


async def _write_folder(
    ground: Ground, request: ActionRequest, target: str
) -> str | None:
    await ground.mailbox.create_folder(request.ref.account_id, target)
    return None


async def _reached_folder(
    ground: Ground, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    found = await ground.mailbox.folder_at(request.ref.account_id, target)
    return None, found is not None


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


async def _write_draft(
    ground: Ground, request: ActionRequest, target: str
) -> str | None:
    form = request.forward_as or "inline"  # the executor checked it
    return await ground.mailbox.draft_forward(request.ref, request.recipients, form)


async def _reached_draft(
    ground: Ground, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    # Found among the drafts it may be one the owner wrote: its id is not
    # kept, so it is never sent.
    draft = await ground.mailbox.forward_drafted(request.ref, request.recipients)
    return None, draft is not None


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


async def _write_send(
    ground: Ground, request: ActionRequest, target: str
) -> str | None:
    return await sends.send(ground.mailbox, ground.agent, request.ref, target)


async def _reached_send(
    ground: Ground, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    """Asked again with its key, which answers its job when it was taken
    and takes it when it was not: either way it is."""
    return await sends.send(ground.mailbox, ground.agent, request.ref, target), True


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


KINDS: dict[Action, Kind] = {
    Action.ADD_KEYWORD: Kind(
        _admit_keyword,
        _plan_keyword,
        write=_write_add_keyword,
        reached=_reached_add_keyword,
    ),
    Action.REMOVE_KEYWORD: Kind(
        _admit_keyword,
        _plan_keyword,
        write=_write_remove_keyword,
        reached=_reached_remove_keyword,
    ),
    Action.MOVE_TO_FOLDER: Kind(
        _admit_move,
        _plan_move,
        gate=True,
        folders=True,
        write=_write_move,
        reached=_reached_move,
    ),
    Action.CREATE_FOLDER: Kind(
        _admit_folder,
        _plan_folder,
        gate=True,
        folders=True,
        write=_write_folder,
        reached=_reached_folder,
        records_folder=True,
    ),
    Action.DRAFT_FORWARD: Kind(
        _admit_draft,
        _plan_draft,
        _before_draft,
        gate=True,
        write=_write_draft,
        reached=_reached_draft,
    ),
    Action.SEND_FORWARD: Kind(
        _admit_send,
        _plan_send,
        _before_send,
        gate=True,
        present_counts=True,
        write=_write_send,
        reached=_reached_send,
    ),
    # A message not handed on is marked as nothing.
    Action.HAND_OVER: Kind(
        _admit_hand_over, _plan_hand_over, _before_hand_over, _hand_over, gate=True
    ),
}
