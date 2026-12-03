"""What the executor needs of the mailbox: the message as it is now,
the folders of its account, and the writes the executor may make."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from ..records import FolderRef, MailMessage, MessageRef, SharedFile

__all__ = ["Writer"]


class Writer(Protocol):
    """What the executor needs of the mailbox."""

    async def message(self, ref: MessageRef) -> MailMessage:
        """The message as it is now."""

    async def folder_at(self, account_id: str, path: str) -> FolderRef | None:
        """The folder at ``path``, or None when there is none."""

    async def folders(
        self, account_id: str, *, fresh: bool = False
    ) -> dict[str, FolderRef]:
        """The folders of an account by id, read anew with ``fresh``."""

    async def add_keyword(self, ref: MessageRef, keyword: str) -> None:
        """Set ``keyword`` on the message."""

    async def remove_keyword(self, ref: MessageRef, keyword: str) -> None:
        """Take ``keyword`` off the message."""

    async def move(self, ref: MessageRef, folder_id: str) -> None:
        """Move the message into the folder of ``folder_id``."""

    async def create_folder(self, account_id: str, path: str) -> FolderRef:
        """Make the folder at ``path``, its parent there already."""

    async def draft_forward(
        self, ref: MessageRef, recipients: Iterable[str], forward_as: str
    ) -> str:
        """Put a forward of the message into the drafts folder. Answers the
        id of the draft."""

    async def send_draft(self, account_id: str, draft_id: str, key: str) -> str:
        """Hand the draft to the outbox, with ``key`` as its
        ``Idempotency-Key``. Answers the id of the job."""

    async def send_state(self, account_id: str, job_id: str) -> str:
        """Where the job of the outbox stands."""

    async def share(self, ref: MessageRef, attachment_id: str) -> SharedFile:
        """A link to an attachment of the message, fetched once."""

    async def forward_drafted(
        self, ref: MessageRef, recipients: Iterable[str]
    ) -> str | None:
        """The id of a draft that forwards the message to ``recipients``,
        or None."""
