"""Writing tools: change mail, create, rename and move a folder."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from benethos_mailbox_common.mail import marks

from ..errors import ToolError
from ..rendering import answers
from ..rendering import mail as render
from .base import AccountId, FolderId, changes, client

MAX_BATCH = 100

Folders = Annotated[
    list[str] | None,
    Field(
        max_length=20,
        description=(
            "Folder ids or roles. Only where a mail can be in several folders at once"
        ),
    ),
]

Keywords = Annotated[
    list[str] | None,
    Field(
        max_length=50,
        description="Keywords: a word of your own, or a mark among the "
        "account's marks_written, such as " + marks.JUNK.keyword,
    ),
]


async def update_messages(
    account_id: AccountId,
    message_ids: Annotated[
        list[str],
        Field(
            min_length=1,
            max_length=MAX_BATCH,
            description="Mails of that account, by the ids search_messages answers",
        ),
    ],
    unread: Annotated[
        bool | None, Field(description="true: mark unread. false: mark read")
    ] = None,
    starred: Annotated[
        bool | None, Field(description="true: star. false: take the star off")
    ] = None,
    move_to: Annotated[
        str | None,
        Field(
            description="Folder id, or a role such as archive, inbox, junk. Not drafts"
        ),
    ] = None,
    add_folders: Folders = None,
    remove_folders: Folders = None,
    add_keywords: Keywords = None,
    remove_keywords: Keywords = None,
    trash: Annotated[
        bool, Field(description="Into the trash, alone and without other changes")
    ] = False,
) -> answers.Outcome:
    """Change mails of one account: mark read or unread, star, move,
    archive, add and remove keywords, or put into the trash. Each mail is
    changed on its own: the answer lists the ids done and the ids that
    failed, with the reason. move_to archive archives on every account that
    can. Ids stay the same after a move. trash goes alone, moves mail to the
    trash and deletes nothing for good. Where a mail can be in several
    folders at once, move_to takes it out of the others, add_folders puts it
    in one more, remove_folders takes it out of one, and remove_folders
    inbox archives it. Needs `write` in the account's `can`. To change the
    text of a draft, use update_draft."""
    labels = (add_folders, remove_folders, add_keywords, remove_keywords)
    if trash:
        if (
            unread is not None
            or starred is not None
            or move_to is not None
            or any(labels)
        ):
            raise ToolError("trash goes alone, without other changes")
        outcome = await client().trash_messages(account_id, message_ids)
    else:
        if unread is None and starred is None and move_to is None and not any(labels):
            raise ToolError(
                "nothing to change: give unread, starred, move_to, add_folders, "
                "remove_folders, add_keywords, remove_keywords or trash"
            )
        if move_to is not None and (add_folders or remove_folders):
            raise ToolError("move_to sets the folder: not beside add or remove")
        outcome = await client().update_messages(
            account_id,
            message_ids,
            unread=unread,
            starred=starred,
            folder_id=move_to,
            add_folder_ids=add_folders or None,
            remove_folder_ids=remove_folders or None,
            add_keywords=add_keywords or None,
            remove_keywords=remove_keywords or None,
        )
    return render.outcome(outcome)


async def create_folder(
    account_id: AccountId,
    name: Annotated[str, Field(max_length=200, description="The new folder's name")],
    parent: Annotated[
        str | None,
        Field(description="Folder id or role to create it in. Left out: the top"),
    ] = None,
) -> answers.FolderName:
    """Create a folder in an account. Answers its id, which update_messages
    takes as move_to. A name already used in that place is refused. It fails
    on an account without folders, which list_accounts names under
    `unsupported`. Needs `write` in the account's `can`. To rename or move a
    folder that exists, use update_folder. Folders are not deleted by any
    tool."""
    folder = await client().create_folder(account_id, name, parent)
    return render.folder_name(folder)


async def update_folder(
    account_id: AccountId,
    folder_id: FolderId,
    name: Annotated[
        str | None, Field(max_length=200, description="The new name")
    ] = None,
    parent: Annotated[
        str | None, Field(description="Folder id or role to move it into")
    ] = None,
    to_top: Annotated[bool, Field(description="Move it to the top")] = False,
) -> answers.FolderName:
    """Rename a folder or move it, with the mail and the folders inside.
    Answers its id from now on, which can change with the name and the
    place. Other mail programs then find the folder under its new name. A
    folder with a role, such as the inbox, is refused. Give name, parent or
    to_top, and never parent beside to_top. Needs `write` in the account's
    `can`. To make a new folder, use create_folder. Folders are not deleted
    by any tool."""
    if parent is not None and to_top:
        raise ToolError("parent or to_top, not both")
    if name is None and parent is None and not to_top:
        raise ToolError("nothing to change: give name, parent or to_top")
    moved: dict[str, Any] = {"parent_id": None} if to_top else {}
    if parent is not None:
        moved["parent_id"] = parent
    folder = await client().update_folder(account_id, folder_id, name=name, **moved)
    return render.folder_name(folder)


TOOLS = (
    # Setting a flag or a folder again changes nothing. A message in the
    # trash already is refused, not deleted.
    changes(
        update_messages,
        "Change messages",
        "write",
        "batch_messages",
        destructive=True,
        idempotent=True,
    ),
    changes(
        create_folder,
        "Create a folder",
        "write",
        "create_folder",
        destructive=False,
        idempotent=False,
    ),
    # A rename changes where other mail programs find the folder. The same
    # name and place again change nothing.
    changes(
        update_folder,
        "Rename or move a folder",
        "write",
        "update_folder",
        destructive=True,
        idempotent=True,
    ),
)
