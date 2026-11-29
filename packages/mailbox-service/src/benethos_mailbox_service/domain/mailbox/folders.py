"""The folders of one account: listed, created, renamed, moved and
deleted under the caller's rights and the folders its grants reach, and
a role such as ``inbox`` read as the folder that has it.

Reached through ``MailboxService``, which uses the roles for messages
too.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress

from ...data.models import (
    OUTSIDE_ALL,
    Folder,
    FolderCreate,
    FolderRole,
    FolderUpdate,
    MessageUpdate,
)
from ...data.providers import is_emulated_all
from ...errors import (
    ConflictError,
    MailboxServiceError,
    NotSupportedError,
    missing,
)
from ..accounts import writes
from ..rights import Access
from .calls import Calls
from .reach import Reach, outside, permitted, reach_of, require_folder, upwards


class Folders:
    """Folder calls under the caller's rights. The provider's own calls
    go through ``calls``."""

    def __init__(self, calls: Calls) -> None:
        self._calls = calls

    async def list_folders(self, access: Access, account_id: str) -> list[Folder]:
        """The account's folders, those the grants reach where they name
        folders."""
        access.require("list_folders", account_id)
        folders = await self.all(account_id)
        reach = await reach_of(self._calls, access, "list_folders", account_id, folders)
        return folders if reach is None else [f for f in folders if f.id in reach.ids]

    async def create_folder(
        self, access: Access, account_id: str, new: FolderCreate
    ) -> Folder:
        """Where the grants name folders, only inside one of them."""
        await permitted(self._calls, access, "create_folder", account_id)
        folders = None if new.parent_id is None else await self.all(account_id)
        parent = None if folders is None else _parent(folders, new.parent_id)
        reach = await reach_of(
            self._calls, access, "create_folder", account_id, folders
        )
        if reach is not None:
            if parent is None:
                raise outside("create_folder", "at the top")
            require_folder(reach, parent)
        return await self._calls.call(
            account_id, lambda p: writes(p).create_folder(new.name, parent)
        )

    async def update_folder(
        self, access: Access, account_id: str, folder_id: str, changes: FolderUpdate
    ) -> Folder:
        """Rename or move. Folders with a role stay where mail clients expect
        them. The messages inside keep their ids: a sync follows them. A
        move below the trash needs delete_message as well."""
        await permitted(self._calls, access, "update_folder", account_id)
        folder, folders, reach = await self._own_folder(
            access, "update_folder", account_id, folder_id
        )
        name = changes.name or folder.name
        parent = (
            _parent(folders, changes.parent_id) if changes.moves else folder.parent_id
        )
        if reach is not None and changes.moves:
            if parent is None:
                raise outside("update_folder", "at the top")
            require_folder(reach, parent)
            if not reach.holds(folder_id, parent):
                raise outside("update_folder", "into the folders of another grant")
        trash = in_trash(folders)
        if changes.moves and parent in trash and folder_id not in trash:
            await self._may_delete(access, account_id, folder_id, folders)
        updated = await self._calls.call(
            account_id, lambda p: writes(p).update_folder(folder_id, name, parent)
        )
        if updated.id != folder_id:
            # Where it fails, the next sync, or the next lookup, follows them.
            with suppress(MailboxServiceError):
                await self._calls.resync(account_id)
        return updated

    async def delete_folder(
        self, access: Access, account_id: str, folder_id: str
    ) -> None:
        """Only an empty folder without subfolders: deleting a folder takes
        its messages with it on many servers, and they cannot be taken back."""
        await permitted(self._calls, access, "delete_folder", account_id)
        folder, folders, _ = await self._own_folder(
            access, "delete_folder", account_id, folder_id
        )
        if any(f.parent_id == folder_id for f in folders):
            raise ConflictError(f"the folder {folder.name} has subfolders")
        contents = await self._calls.call(
            account_id, lambda p: p.folder_contents(folder_id)
        )
        if contents:
            raise ConflictError(
                f"the folder {folder.name} holds {len(contents)} messages: "
                "move or delete them first"
            )
        await self._calls.call(account_id, lambda p: writes(p).delete_folder(folder_id))

    async def all(self, account_id: str) -> list[Folder]:
        """Every folder of the account, whatever the caller reaches."""
        return await self._calls.call(account_id, lambda p: p.list_folders())

    async def listed(
        self, access: Access, account_id: str, folder: str
    ) -> tuple[str, Reach | None]:
        """The folder whose messages are listed, a role resolved, and what
        the grants reach. One the account lacks or out of reach is
        missing, but the folder ``all``, which lists what they reach of
        every folder. The account's folders are asked for once."""
        folders = await self.all(account_id)
        folder = _listed(folders, folder)
        reach = await reach_of(
            self._calls, access, "list_messages", account_id, folders
        )
        if reach is not None and not _is_all(folders, folder):
            require_folder(reach, folder)
        return folder, reach

    async def _may_delete(
        self, access: Access, account_id: str, folder_id: str, folders: list[Folder]
    ) -> None:
        """A folder moved below the trash takes its messages there, as a
        deletion: it needs delete_message as well, and where the grants
        narrow it to folders, on the folder moved."""
        access.require("delete_message", account_id)
        reach = await reach_of(
            self._calls, access, "delete_message", account_id, folders
        )
        if reach is not None and folder_id not in reach.ids:
            raise outside("delete_message", "into the trash")

    async def _own_folder(
        self, access: Access, operation: str, account_id: str, folder_id: str
    ) -> tuple[Folder, list[Folder], Reach | None]:
        """A folder the user made, all the account's folders and the
        caller's reach for ``operation``. A folder outside the reach is
        missing before one with a role is refused, so that its name stays
        unknown."""
        folders = await self.all(account_id)
        folder = next((f for f in folders if f.id == folder_id), None)
        if folder is None:
            raise missing("folder", folder_id)
        reach = await reach_of(self._calls, access, operation, account_id, folders)
        if reach is not None:
            require_folder(reach, folder_id)
        if folder.role is not None:
            raise ConflictError(
                f"the folder {folder.name} is the account's {folder.role}: "
                "it stays as it is"
            )
        return folder, folders, reach


def holder(folders: list[Folder], folder_id: str) -> Callable[[Iterable[str]], bool]:
    """Whether a message in these folders is in ``folder_id``. The folder
    with the role ``all`` holds every message but those in the trash and
    junk, which carry no id of it."""
    found = find_folder(folders, folder_id)
    if found is None or found.role is not FolderRole.ALL:
        return lambda folder_ids: folder_id in folder_ids
    left_out = {f.id for f in folders if f.role in OUTSIDE_ALL}
    return lambda folder_ids: not left_out.intersection(folder_ids)


def with_roles_resolved(folders: list[Folder], changes: MessageUpdate) -> MessageUpdate:
    """The changes with every role among the folders they name resolved:
    ``501`` for a role the account has no folder for. A move to
    ``archive`` goes to the server's own ``all`` where the account has no
    archive folder (``archived``)."""
    update: dict[str, list[str]] = {
        field: [resolved(folders, wanted) for wanted in named]
        for field in ("add_folder_ids", "remove_folder_ids")
        if (named := getattr(changes, field))
    }
    if changes.folder_ids:
        update["folder_ids"] = [archived(folders, f) for f in changes.folder_ids]
    return changes.model_copy(update=update)


def archived(folders: list[Folder], wanted: str) -> str:
    """The folder a move to ``wanted`` goes into. ``archive`` on an
    account without an archive folder, whose server keeps an ``all`` of
    its own, is that ``all``: a move there takes the message out of every
    other folder, which is archiving there (UNIFORM decision 6.13). An
    ``all`` the adapter emulates takes no move, so there it stays ``501``."""
    if wanted == FolderRole.ARCHIVE.value and find_folder(folders, wanted) is None:
        own = next(
            (f for f in folders if f.role is FolderRole.ALL and not is_emulated_all(f)),
            None,
        )
        if own is not None:
            return own.id
    return resolved(folders, wanted)


def require_listed(folders: list[Folder], changes: MessageUpdate) -> None:
    """Each folder the changes name must be one the account lists: any
    other is missing, also another spelling of a listed folder's id.
    Checked after the grants, so that a caller they narrow to folders
    learns nothing of those out of its reach."""
    for wanted in changes.named_folders():
        _listed(folders, wanted)


def in_trash(folders: list[Folder]) -> frozenset[str]:
    """The ids of the trash and of every folder below it."""
    by_id = {f.id: f for f in folders}

    def below_the_trash(folder: Folder) -> bool:
        return any(f.role is FolderRole.TRASH for f in upwards(folder, by_id))

    return frozenset(f.id for f in folders if below_the_trash(f))


def is_role(folder: str) -> bool:
    return folder in FolderRole.__members__.values()


def find_folder(folders: list[Folder], wanted: str) -> Folder | None:
    """The folder with this id, or with this role."""
    return next(
        (f for f in folders if f.id == wanted or (f.role and f.role.value == wanted)),
        None,
    )


def _is_all(folders: list[Folder], folder_id: str) -> bool:
    """Whether the folder is the one with the role ``all``."""
    found = find_folder(folders, folder_id)
    return found is not None and found.role is FolderRole.ALL


def _parent(folders: list[Folder], folder: str | None) -> str | None:
    """The folder a folder goes into, a role resolved: one the account
    lists, or None for the top."""
    return None if folder is None else _listed(folders, folder)


def _listed(folders: list[Folder], folder: str) -> str:
    """The id of a folder the account lists, by its id or its role."""
    found = resolved(folders, folder)
    if not any(f.id == found for f in folders):
        raise missing("folder", folder)
    return found


def resolved(folders: list[Folder], folder: str) -> str:
    """A folder id as it is, or the id of the folder with that role:
    ``501`` where the account has none."""
    if not is_role(folder):
        return folder
    match = find_folder(folders, folder)
    if match is None:
        raise NotSupportedError(f"the account has no {folder} folder")
    return match.id
