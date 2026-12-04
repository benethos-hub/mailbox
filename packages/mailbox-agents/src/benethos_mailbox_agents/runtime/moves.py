"""A message moved into a folder: what the executor checks and plans for
it, and whether the agent moved the message once already. :mod:`.actions`
decides, :mod:`.kinds` names this module for the move."""

from __future__ import annotations

from ..contract import Action, ActionRequest
from ..errors import ActionRefusedError
from ..records import MailMessage, MessageRef
from ..store import Store
from . import places
from .outcomes import Plan, well_formed
from .writer import Writer

__all__ = ["OwnersChoiceError", "admissible", "moved_before", "plan"]


class OwnersChoiceError(Exception):
    """The message was moved by the agent once already: a move asked again
    is not taken, the folder it lies in now is the owner's choice."""


def admissible(request: ActionRequest) -> None:
    """Refuse a move that names no folder, or a path that is not names
    between slashes."""
    if not request.folder:
        raise ActionRefusedError("a move names no folder")
    well_formed(request.folder)


def moved_before(store: Store, ref: MessageRef) -> bool:
    """Whether the agent moved the message once already: then the
    owner's choice of folder stands (decided 2026-11-18). A move only
    recorded does not count."""
    return any(
        row.action == Action.MOVE_TO_FOLDER.value and row.executed
        for row in store.actions(ref)
    )


async def plan(
    mailbox: Writer,
    store: Store,
    request: ActionRequest,
    message: MailMessage,
    recorded: set[tuple[str, str]],
) -> Plan | None:
    """A move: refused into a folder that is not there or forbidden,
    recorded only below a folder recorded only, as ``recorded`` names it
    by account and path, None when the message lies in its target
    already."""
    account = request.ref.account_id
    path = request.folder or ""  # never empty, admissible checked it
    folder = await mailbox.folder_at(account, path)
    before = [f.id for f in message.folders]
    # Moved once already and not in the target: the owner's choice
    # stands, also where the target is missing.
    if moved_before(store, request.ref) and (folder is None or before != [folder.id]):
        raise OwnersChoiceError
    if folder is None and (account, path) in recorded:
        # Its folder was recorded only, by the stage or held: so is
        # the move, which has no target to send.
        return Plan(path, {"folders": before}, "", record_only=True)
    if folder is None:
        raise ActionRefusedError("the target folder does not exist")
    if await places.forbidden(mailbox, account, folder):
        raise ActionRefusedError("no agent moves a message there")
    if before == [folder.id]:
        return None
    return Plan(folder.path, {"folders": before}, folder.id)
