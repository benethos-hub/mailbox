"""Where the executor may act: whether a folder is the trash, junk or spam
or lies below one, and how it plans a folder to make. :mod:`.actions`
decides, this module looks at the folders of the account for it."""

from __future__ import annotations

from ..contract import Agent
from ..errors import ActionRefusedError
from ..records import DISCARD_ROLES, FolderRef, MailMessage
from .outcomes import Plan, in_another_case, well_formed
from .writer import Writer

__all__ = [
    "FORBIDDEN_ROLES",
    "admissible_folder",
    "forbidden",
    "in_forbidden",
    "plan_folder",
]

# Folders no agent moves a message into: a move there is a deletion.
FORBIDDEN_ROLES = DISCARD_ROLES


def admissible_folder(path: str | None) -> None:
    """Refuse a folder to make that has no path, or a path that is not
    names between slashes."""
    if not path:
        raise ActionRefusedError("a folder to make has no path")
    well_formed(path)


async def plan_folder(
    mailbox: Writer,
    agent: Agent,
    account_id: str,
    path: str | None,
    recorded: set[tuple[str, str]],
) -> Plan | None:
    """A folder to make: refused unless the agent may make it, given
    the account's folders by path. None when it exists. Refused when
    its name exists in another case, which the service would make as a
    second folder (measured 2026-11-18), when the folder above it is
    missing, and below the trash, junk or spam. Recorded only when the
    folder above it was recorded only, as ``recorded`` names it by
    account and path."""
    path = path or ""  # never empty, the executor checked it
    known = await mailbox.folders(account_id)
    if not agent.may_create(path, {f.path: f for f in known.values()}):
        raise ActionRefusedError(f"{agent.name} may not make that folder")
    if await mailbox.folder_at(account_id, path) is not None:
        return None
    # Read again, not doubled: folder_at replaces the cached list when
    # it misses, and only the fresh list answers for another case.
    fresh = await mailbox.folders(account_id)
    if in_another_case(path, (f.path for f in fresh.values())):
        raise ActionRefusedError("a folder of that name exists in another case")
    above = path.rpartition("/")[0]
    if above and (account_id, above) in recorded:
        return Plan(path, {}, path, record_only=True)
    if above:
        parent = await mailbox.folder_at(account_id, above)
        if parent is None:
            raise ActionRefusedError("the folder above it does not exist")
        if await forbidden(mailbox, account_id, parent):
            raise ActionRefusedError("no agent makes a folder there")
    return Plan(path, {}, path)


async def in_forbidden(mailbox: Writer, account_id: str, message: MailMessage) -> bool:
    """Whether ``message`` lies in the trash, junk or spam, or below one."""
    for folder in message.folders:
        if await forbidden(mailbox, account_id, folder):
            return True
    return False


async def forbidden(mailbox: Writer, account_id: str, folder: FolderRef) -> bool:
    """Whether ``folder`` is the trash, junk or spam, or lies below one."""
    if folder.role in FORBIDDEN_ROLES:
        return True
    known = await mailbox.folders(account_id)
    return any(
        folder.path.startswith(f"{other.path}/")
        for other in known.values()
        if other.role in FORBIDDEN_ROLES
    )
