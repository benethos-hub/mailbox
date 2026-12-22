"""Folders of a mailbox, and changes to them."""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, Field


class FolderRole(StrEnum):
    """Special-use role, after RFC 6154 and JMAP."""

    INBOX = "inbox"
    SENT = "sent"
    DRAFTS = "drafts"
    TRASH = "trash"
    JUNK = "junk"
    ARCHIVE = "archive"
    ALL = "all"


# The folder with the role ``all`` holds every message but those in these.
OUTSIDE_ALL = frozenset({FolderRole.TRASH, FolderRole.JUNK})


class Folder(BaseModel):
    id: str
    name: str
    role: FolderRole | None = None
    parent_id: str | None = None
    total: int | None = None
    unread: int | None = None
    subscribed: bool | None = Field(
        default=None,
        description=(
            "Whether the folder is subscribed on the server (IMAP). Mail "
            "clients such as Outlook show only subscribed folders, and the "
            "inbox always. Null where the provider has no subscriptions."
        ),
    )


# A folder name as shown, 1 to 200 characters: no control characters of
# either block, no line or paragraph separator, no IMAP wildcards, and no
# white space at its start or its end, so a name of blanks alone is
# refused too. A name is refused, never trimmed: a server may trim it at
# CREATE and then know it under another name. The engine of the pattern
# counts every white space of Unicode as ``\s``, NBSP (U+00A0), U+2003
# and U+3000 among them.
_CONTROLS = r"\x00-\x1f\x7f-\x9f\u2028\u2029"
_NEVER = rf"{_CONTROLS}*%"
# What the name of no folder holds, whoever made it, and a lone surrogate,
# which no store can write.
FOLDER_CONTROLS = re.compile(rf"[{_CONTROLS}\ud800-\udfff]")
FOLDER_NAME_PATTERN = rf"^[^\s{_NEVER}](?:[^{_NEVER}]{{0,198}}[^\s{_NEVER}])?$"


class FolderCreate(BaseModel):
    name: str = Field(pattern=FOLDER_NAME_PATTERN)
    parent_id: str | None = Field(
        default=None,
        description=(
            "The folder to create it in, by id or by a role such as `inbox`. "
            "Left out: the top."
        ),
    )


class FolderUpdate(BaseModel):
    """Rename or move a folder. Fields left out stay as they are."""

    name: str | None = Field(default=None, pattern=FOLDER_NAME_PATTERN)
    parent_id: str | None = Field(
        default=None,
        description="The new parent, a folder id or a role such as `archive`. "
        "`null` moves it to the top.",
    )

    @property
    def moves(self) -> bool:
        return "parent_id" in self.model_fields_set
