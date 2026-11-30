"""Gmail and Google Workspace over the Gmail API (CONCEPT 5.3, 5.5).

JSON over HTTPS, no Google SDK. Every call carries the account's access
token from its ``TokenSource``. A refused token is renewed once. If it is
refused again, the account needs a new sign-in.

Ids are Gmail's own and stay when a message moves (``STABLE_IDS``).
Labels are folders, so a message can be in several (``LABELS``). The
labels below ``Keywords`` are its keywords instead (``KEYWORDS``). Each
message names its thread, which Gmail reads as a whole (``THREADS``). The
sync asks what changed since a history id (``DELTA``). There is no
push: Gmail pushes through Cloud Pub/Sub only, which needs more of
Google Cloud set up. The worker asks instead.

The parts are in ``api`` (the wire), ``messages``, ``folders``,
``keywords``, ``sending`` (with the drafts) and ``changes``.
``live/mailbox-service/gmail.py`` checks them against a Gmail account.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from datetime import datetime

import anyio

from ....common.clock import utc_now
from ....errors import MailboxServiceError
from ...mail import ThreadHeaders
from ...models import (
    Abilities,
    AttachmentContent,
    Capability,
    Folder,
    Mark,
    Message,
    MessageFilter,
    MessageSummary,
    MessageUpdate,
    Page,
    SentMessage,
)
from ...protocols import ApiClient
from ..base import FolderChanges, ThreadMessages, TokenSource
from . import folders, messages, reading, sending
from .api import GmailApi
from .changes import Changes
from .shapes import Profile

ABILITIES = Abilities.of(
    {
        Capability.READ_STATE,
        Capability.STARS,
        Capability.KEYWORDS,
        Capability.FOLDERS,
        Capability.MOVE,
        Capability.TRASH,
        Capability.PURGE,
        Capability.LABELS,
        Capability.SEARCH,
        Capability.DRAFTS,
        Capability.SEND,
        Capability.SENT_COPY,
        Capability.THREADS,
        Capability.EXTERNAL_CHANGES,
        Capability.SENDER_CHECK,
    },
    read={Mark.DRAFT},
)


class GmailProvider:
    stable_ids = True
    indexed_threads = False

    def __init__(
        self,
        tokens: TokenSource,
        http: ApiClient | None = None,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = utc_now,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        self._api = GmailApi(tokens, http, clock, sleep)
        self._changes = Changes(self._api, now)

    # --- Reads ------------------------------------------------------------------------

    async def list_folders(self) -> list[Folder]:
        return await folders.list_folders(self._api)

    async def list_messages(
        self,
        folder_id: str,
        *,
        limit: int,
        cursor: str | None,
        search: MessageFilter | None = None,
    ) -> Page[MessageSummary]:
        return await messages.list_messages(self._api, folder_id, limit, cursor, search)

    async def get_message(self, message_id: str) -> Message:
        return await messages.get_message(self._api, message_id)

    async def summaries(self, message_ids: list[str]) -> dict[str, MessageSummary]:
        return await reading.summaries(self._api, message_ids)

    async def folders_of(self, message_ids: list[str]) -> dict[str, list[str]]:
        return await reading.folders_of(self._api, message_ids)

    async def get_attachment(
        self, message_id: str, attachment_id: str
    ) -> AttachmentContent:
        return await messages.get_attachment(self._api, message_id, attachment_id)

    async def get_raw(self, message_id: str) -> bytes:
        return await messages.get_raw(self._api, message_id)

    async def folder_states(self) -> dict[str, str]:
        return await self._changes.folder_states()

    async def folder_contents(self, folder_id: str) -> list[str]:
        return await self._changes.folder_contents(folder_id)

    async def message_headers(self, message_ids: list[str]) -> dict[str, ThreadHeaders]:
        return await self._changes.message_headers(message_ids)

    async def thread_messages(self, thread_id: str, limit: int) -> ThreadMessages:
        return await messages.thread_messages(self._api, thread_id, limit)

    async def abilities(self) -> Abilities:
        """The same for every Gmail account. Its labels are the folders,
        the keywords labels below ``Keywords``, and its receiving server
        is known. A draft shows by its label, but no mark can be set
        (UNIFORM 6.4)."""
        return ABILITIES

    async def verify(self) -> None:
        self._api.forget()
        self._api.tokens.forget_refusal()
        await self._api.read(Profile, "GET", "/profile")

    async def close(self) -> None:
        await self._api.close()

    # --- Writes -----------------------------------------------------------------------

    async def create_folder(self, name: str, parent_id: str | None) -> Folder:
        return await folders.create_folder(self._api, name, parent_id)

    async def update_folder(
        self, folder_id: str, name: str, parent_id: str | None
    ) -> Folder:
        return await folders.update_folder(self._api, folder_id, name, parent_id)

    async def delete_folder(self, folder_id: str) -> None:
        await folders.delete_folder(self._api, folder_id)

    async def update_messages(
        self, message_ids: list[str], changes: MessageUpdate
    ) -> dict[str, MessageSummary | MailboxServiceError]:
        return await messages.update_messages(self._api, message_ids, changes)

    async def delete_messages(
        self, message_ids: list[str], permanent: bool
    ) -> dict[str, MessageSummary | None | MailboxServiceError]:
        return await messages.delete_messages(self._api, message_ids, permanent)

    # --- Sends, Drafts ----------------------------------------------------------------

    async def send(self, raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        return await sending.send(self._api, raw, sender, recipients)

    async def find_sent(self, message_id_header: str) -> bool:
        return await sending.find_sent(self._api, message_id_header)

    async def list_drafts(
        self, *, limit: int, cursor: str | None
    ) -> Page[MessageSummary]:
        return await sending.list_drafts(self._api, limit, cursor)

    async def save_draft(self, raw: bytes, replaces: str | None) -> MessageSummary:
        return await sending.save_draft(self._api, raw, replaces)

    async def get_draft(self, draft_id: str) -> bytes:
        return await sending.get_draft(self._api, draft_id)

    async def delete_draft(self, draft_id: str) -> None:
        await sending.delete_draft(self._api, draft_id)

    # --- Deltas -----------------------------------------------------------------------

    async def folder_changes(
        self, folder_id: str, token: str | None, since: datetime | None = None
    ) -> FolderChanges:
        return await self._changes.folder_changes(folder_id, token, since)
