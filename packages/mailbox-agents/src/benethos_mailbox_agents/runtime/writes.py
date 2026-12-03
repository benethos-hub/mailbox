"""The writes of the executor: an action taken through the mailbox, and
whether its result is there after a write whose answer did not come.
:mod:`.actions` decides whether to take it, this module takes it."""

from __future__ import annotations

from ..contract import Action, ActionRequest, Agent
from . import sends
from .writer import Writer

__all__ = ["reached", "take"]


async def take(
    mailbox: Writer, agent: Agent, request: ActionRequest, target: str
) -> str | None:
    """Take the action. Answers the id of what it made: the draft of a
    forward drafted, the job of a forward sent."""
    if request.action is Action.ADD_KEYWORD:
        await mailbox.add_keyword(request.ref, target)
    elif request.action is Action.REMOVE_KEYWORD:
        await mailbox.remove_keyword(request.ref, target)
    elif request.action is Action.CREATE_FOLDER:
        await mailbox.create_folder(request.ref.account_id, target)
    elif request.action is Action.DRAFT_FORWARD:
        form = request.forward_as or "inline"  # the executor checked it
        return await mailbox.draft_forward(request.ref, request.recipients, form)
    elif request.action is Action.SEND_FORWARD:
        return await sends.send(mailbox, agent, request.ref, target)
    else:
        await mailbox.move(request.ref, target)
    return None


async def reached(
    mailbox: Writer, agent: Agent, request: ActionRequest, target: str
) -> tuple[str | None, bool]:
    """The id of what the action made, if any, and whether its result is
    there now. A send is asked again with its key, which answers its job
    when it was taken and takes it when it was not: either way it is."""
    if request.action is Action.CREATE_FOLDER:
        found = await mailbox.folder_at(request.ref.account_id, target)
        return None, found is not None
    if request.action is Action.DRAFT_FORWARD:
        # Found among the drafts it may be one the owner wrote: its id is
        # not kept, so it is never sent.
        draft = await mailbox.forward_drafted(request.ref, request.recipients)
        return None, draft is not None
    if request.action is Action.SEND_FORWARD:
        return await sends.send(mailbox, agent, request.ref, target), True
    message = await mailbox.message(request.ref)
    if request.action is Action.MOVE_TO_FOLDER:
        return None, [f.id for f in message.folders] == [target]
    added = message.has_keyword(target) == (request.action is Action.ADD_KEYWORD)
    return None, added
