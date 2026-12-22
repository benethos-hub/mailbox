"""Folders and messages: of one account, and across accounts.

The service callers use for mail. Provider calls under our ids are
``calls``. The folders are ``folders``, the checks of a message's
folders against the grants ``guards``, the threads ``threads``, sending
and drafts ``outgoing``, all reached through this service.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import Any

from ...common.clock import utc_now
from ...common.settable import Settable
from ...data.models import (
    Attachment,
    AttachmentContent,
    BatchItemResult,
    BatchResult,
    ChangePage,
    ChangeRecord,
    Folder,
    FolderCreate,
    FolderRole,
    FolderUpdate,
    ItemError,
    Mark,
    Message,
    MessageBatch,
    MessageFilter,
    MessagePage,
    MessageSummary,
    MessageUpdate,
    Page,
    Thread,
    ThreadSummary,
)
from ...data.storage import OutboxRepository
from ...errors import BadRequestError, MailboxServiceError, missing, missing_message
from ..accounts import Adapters, for_delete, for_list, for_update
from ..activity import ActivityLog, Actor
from ..activity import mailbox as said
from ..rights import Access
from ..sync import SyncService
from .across import AcrossAccounts, in_reach
from .calls import Calls, public
from .cursors import Cursors
from .folders import Folders, require_listed, with_roles_resolved
from .guards import Guards, Lookups
from .outgoing import RETRY_HOURS, Idempotency, Outgoing, SendControl
from .reach import of_the_account, permitted, reach_of
from .reading import Reading
from .threads import THREAD_MESSAGES, Threads

# What a link to an attachment needs, when it is made and when it is used.
SHARING = ("get_attachment", "share_attachment")


class MailboxService:
    """Callers see our stable message ids (``sync``), providers their own."""

    def __init__(
        self,
        adapters: Adapters,
        sync: SyncService,
        idempotency: Idempotency,
        sends: SendControl,
        outbox: OutboxRepository,
        clock: Callable[[], datetime] = utc_now,
        activity: ActivityLog | None = None,
        thread_messages: Settable[int] = THREAD_MESSAGES,
        outbox_retry_hours: Settable[int] = RETRY_HOURS,
    ) -> None:
        self._activity = activity or ActivityLog(clock)
        self._calls = Calls(adapters, sync)
        self._reading = Reading(self._calls, sync)
        self._cursors = Cursors()
        self._changes = sync.feed
        self._across = AcrossAccounts(self._calls, clock)
        self._folders = Folders(self._calls)
        self._guards = Guards(self._calls, self._reading, self._folders)
        self._threads = Threads(self._calls, self._folders, thread_messages)
        # Sending, drafts and the audit of sends: mailbox.outgoing.send_message.
        self.outgoing = Outgoing(
            self._calls,
            self._reading,
            idempotency,
            sends,
            self._cursors,
            outbox,
            clock,
            activity,
            retry_hours=outbox_retry_hours,
        )

    # --- folders ----------------------------------------------------------------------

    async def list_folders(self, access: Access, account_id: str) -> list[Folder]:
        """The account's folders, those the grants reach where they name
        folders."""
        return await self._folders.list_folders(access, account_id)

    async def create_folder(
        self, access: Access, account_id: str, new: FolderCreate
    ) -> Folder:
        """Where the grants name folders, only inside one of them."""
        return await self._folders.create_folder(access, account_id, new)

    async def update_folder(
        self, access: Access, account_id: str, folder_id: str, changes: FolderUpdate
    ) -> Folder:
        """Rename or move. Folders with a role stay where mail clients expect
        them. The messages inside keep their ids: a sync follows them. A
        move below the trash needs delete_message as well."""
        return await self._folders.update_folder(access, account_id, folder_id, changes)

    async def delete_folder(
        self, access: Access, account_id: str, folder_id: str
    ) -> None:
        """Only an empty folder without subfolders: deleting a folder takes
        its messages with it on many servers, and they cannot be taken back."""
        await self._folders.delete_folder(access, account_id, folder_id)

    # --- the changes the grants let a caller hear of --------------------------------

    async def hearing(
        self, access: Access, account_id: str
    ) -> Callable[[ChangeRecord], bool] | None:
        """What of the account's changes the caller may hear of, None for
        all: the change feed and the webhooks."""
        reach = await reach_of(self._calls, access, "list_changes", account_id)
        return reach.hears if reach is not None else None

    async def hearing_now(
        self, access: Access, account_id: str
    ) -> Callable[[ChangeRecord], bool | None] | None:
        """``hearing`` for a list of several accounts: one whose folders
        cannot be read now leaves its changes about a message not known
        yet, instead of failing the others."""
        try:
            return await self.hearing(access, account_id)
        except MailboxServiceError:
            return of_the_account

    # --- messages of one account ------------------------------------------------------

    async def list_messages(
        self,
        access: Access,
        account_id: str,
        *,
        folder_id: str | None,
        search: MessageFilter | None = None,
        limit: int,
        cursor: str | None,
    ) -> Page[MessageSummary]:
        """One account's messages, newest first. ``folder_id`` may also be a
        role such as ``inbox``. Without one: the inbox."""
        await permitted(
            self._calls, access, "list_messages", account_id, for_list(search)
        )
        folder, reach = await self._folders.listed(
            access, account_id, folder_id or FolderRole.INBOX
        )
        opened = self._cursors.open(cursor)
        page = await self._calls.call(
            account_id,
            lambda p: p.list_messages(
                folder, limit=limit, cursor=opened, search=search
            ),
        )
        if reach is not None:
            page = in_reach(page, reach)
        return self._cursors.sealed(await self._calls.published_page(account_id, page))

    async def get_message(
        self, access: Access, account_id: str, message_id: str
    ) -> Message:
        access.require("get_message", account_id)
        message = await self._reading.message(account_id, message_id)
        reach = await reach_of(self._calls, access, "get_message", account_id)
        if reach is not None and not reach.sees(message.folder_ids):
            raise missing_message(message_id)
        if message.reference is not None and Mark.DRAFT not in message.keywords:
            # Only a draft of this service carries one. In a received mail
            # the header is the sender's.
            message = message.model_copy(update={"reference": None})
        thread = self._calls.thread_of(account_id, message_id)
        return public(message, message_id, account_id, thread)

    async def get_message_summaries(
        self, access: Access, account_id: str, message_ids: list[str]
    ) -> list[MessageSummary]:
        """The summaries of the messages named, in the order asked, an id
        given twice once. One that is unknown, gone or out of the caller's
        reach is left out, the same for each."""
        access.require("get_message_summaries", account_id)
        wanted = list(dict.fromkeys(message_ids))
        found = await self._reading.summaries(account_id, wanted)
        reach = await reach_of(self._calls, access, "get_message_summaries", account_id)
        return [
            found[i]
            for i in wanted
            if i in found and (reach is None or reach.sees(found[i].folder_ids))
        ]

    async def list_threads(
        self,
        access: Access,
        account_id: str,
        *,
        folder_id: str,
        limit: int,
        cursor: str | None,
    ) -> Page[ThreadSummary]:
        """The threads of a folder, newest first: ``threads``."""
        page = await self._threads.list_threads(
            access,
            account_id,
            folder_id=folder_id,
            limit=limit,
            cursor=self._cursors.open(cursor),
        )
        return self._cursors.sealed(page)

    async def get_thread(
        self, access: Access, account_id: str, thread_id: str
    ) -> Thread:
        """A thread with the messages the caller may see, oldest first."""
        return await self._threads.get_thread(access, account_id, thread_id)

    async def update_message(
        self,
        access: Access,
        account_id: str,
        message_id: str,
        changes: MessageUpdate,
    ) -> MessageSummary:
        await permitted(
            self._calls, access, "update_message", account_id, for_update(changes)
        )
        changes, refused = await self._update_refused(
            access, account_id, [message_id], changes
        )
        if refused:
            raise refused[message_id]
        return await self._calls.update_one(account_id, message_id, changes)

    async def _update_refused(
        self, access: Access, account_id: str, ids: list[str], changes: MessageUpdate
    ) -> tuple[MessageUpdate, dict[str, MailboxServiceError]]:
        """``changes`` with its folders resolved, and each message of
        ``ids`` it may not change, with its error: out of reach, then for
        those the grants reach a move into the trash without the right to
        delete, then one into the drafts. A message out of reach answers
        404 whatever the rest would say."""
        looked = self._guards.looking(account_id, ids)
        changes = await _resolved(looked, changes)
        refused = await self._guards.outside(
            access,
            "update_message",
            looked,
            ids,
            changes.named_folders(),
            changes.folder_ids,
        )
        rest = [i for i in ids if i not in refused]
        if rest:
            await _listed(looked, changes)
            refused |= await self._guards.trash_refused(access, looked, rest, changes)
            rest = [i for i in rest if i not in refused]
        if rest:
            refused |= await self._guards.drafts_refused(looked, rest, changes)
        return changes, refused

    async def delete_message(
        self, access: Access, account_id: str, message_id: str, permanent: bool
    ) -> None:
        """Into the trash, or for good: then its own right (CONCEPT 7.5).
        Into the trash from any folder the grants reach, whether they reach
        the trash or not."""
        access.require(_delete_right(permanent), account_id)
        await self._calls.require(account_id, for_delete(permanent))
        await self._guards.require_reached(
            access, _delete_right(permanent), account_id, message_id
        )
        await self._calls.delete_one(account_id, message_id, permanent)
        if permanent:
            self._deleted_for_good(access, account_id, 1)

    async def batch_messages(
        self, access: Access, account_id: str, batch: MessageBatch
    ) -> BatchResult:
        """One action for many messages. The rights are those of the single
        operation, checked once for the whole batch."""
        access.require("batch_messages", account_id)
        outcomes: dict[str, Any]
        if batch.action == "update":
            access.require("update_message", account_id)
            if batch.changes is None:
                raise BadRequestError("an update needs changes")
            await self._calls.require(account_id, for_update(batch.changes))
            changes, refused = await self._update_refused(
                access, account_id, batch.ids, batch.changes
            )
            outcomes = dict(refused)
            rest = [i for i in batch.ids if i not in outcomes]
            if rest:
                outcomes.update(await self._calls.update(account_id, rest, changes))
        else:
            operation = _delete_right(batch.permanent)
            access.require(operation, account_id)
            await self._calls.require(account_id, for_delete(batch.permanent))
            looked = self._guards.looking(account_id, batch.ids)
            outcomes = dict(
                await self._guards.outside(access, operation, looked, batch.ids)
            )
            rest = [i for i in batch.ids if i not in outcomes]
            if rest:
                deleted = await self._calls.delete(account_id, rest, batch.permanent)
                outcomes.update(deleted)
                if batch.permanent:
                    gone = sum(1 for outcome in deleted.values() if outcome is None)
                    self._deleted_for_good(access, account_id, gone)
        return BatchResult(results=[_item(i, outcomes[i]) for i in batch.ids])

    def _deleted_for_good(self, access: Access, account_id: str, count: int) -> None:
        """One line for the messages a request deleted for good, none
        when it deleted none (docs/mailbox-service/LOGGING.md 5.6)."""
        if count:
            self._activity.record(
                said.Erased(by=Actor.of(access), account_id=account_id, count=count)
            )

    async def get_raw(self, access: Access, account_id: str, message_id: str) -> bytes:
        access.require("get_message_raw", account_id)
        await self._guards.require_reached(
            access, "get_message_raw", account_id, message_id
        )
        return await self._calls.on_message(
            account_id, message_id, lambda p, native: p.get_raw(native)
        )

    async def get_attachment(
        self, access: Access, account_id: str, message_id: str, attachment_id: str
    ) -> AttachmentContent:
        access.require("get_attachment", account_id)
        await self._guards.require_reached(
            access, "get_attachment", account_id, message_id
        )
        return await self._reading.attachment(account_id, message_id, attachment_id)

    # --- links to attachments ---------------------------------------------------------

    async def attachment_to_share(
        self, access: Access, account_id: str, message_id: str, attachment_id: str
    ) -> Attachment:
        """What a link to the attachment hands out: its type, size and
        name, the bytes left unread. Needs ``get_attachment`` and
        ``share_attachment`` on the message."""
        for operation in SHARING:
            access.require(operation, account_id)
        message = await self._reading.message(account_id, message_id)
        for operation in SHARING:
            reach = await reach_of(self._calls, access, operation, account_id)
            if reach is not None and not reach.sees(message.folder_ids):
                raise missing_message(message_id)
        found = next((a for a in message.attachments if a.id == attachment_id), None)
        if found is None:
            raise missing("attachment", attachment_id)
        return found

    async def linked_attachment(
        self,
        access: Access,
        account_id: str,
        message_id: str,
        attachment_id: str,
        claim: Callable[[], None],
    ) -> AttachmentContent:
        """The attachment a link hands out, with the rights of the token
        that made it, as they are now. ``claim`` runs once they pass,
        before the bytes are read: it marks the link used, or raises."""
        for operation in SHARING:
            access.require(operation, account_id)
            await self._guards.require_reached(
                access, operation, account_id, message_id
            )
        claim()
        return await self._reading.attachment(account_id, message_id, attachment_id)

    # --- changes ----------------------------------------------------------------------

    async def list_changes(
        self, access: Access, account_id: str, *, since: str | None, limit: int
    ) -> ChangePage:
        """What changed in one account since a point in the change feed."""
        access.require("list_changes", account_id)
        keep = await self.hearing(access, account_id) if since else None
        return self._changes.page([account_id], since, limit=limit, keep=keep)

    async def list_all_changes(
        self,
        access: Access,
        *,
        account_ids: list[str] | None,
        since: str | None,
        limit: int,
    ) -> ChangePage:
        """What changed in several accounts since a point in the change feed.
        Accounts the caller may not read are left out without a word."""
        visible = access.among("list_all_changes", self._calls.ids(), account_ids)
        keep: Callable[[ChangeRecord], bool | None] | None = None
        if since:
            hearing = {a: await self.hearing_now(access, a) for a in visible}
            if any(h is not None for h in hearing.values()):
                keep = partial(_heard, hearing)
        return self._changes.page(visible, since, limit=limit, keep=keep)

    # --- across accounts -------------------------------------------------------------

    async def list_all_messages(
        self,
        access: Access,
        *,
        account_ids: list[str] | None,
        folder_role: FolderRole | None,
        search: MessageFilter | None = None,
        limit: int,
        cursor: str | None,
    ) -> MessagePage:
        """Messages of several accounts, merged newest first: ``across``. Its
        cursor names nothing a caller could make up, so it has no seal."""
        return await self._across.list_all_messages(
            access,
            account_ids=account_ids,
            folder_role=folder_role,
            search=search,
            limit=limit,
            cursor=cursor,
        )


def _heard(
    hearing: dict[str, Callable[[ChangeRecord], bool | None] | None],
    record: ChangeRecord,
) -> bool | None:
    hears = hearing.get(record.account_id)
    return hears is None or hears(record)


def _delete_right(permanent: bool) -> str:
    return "delete_message_permanent" if permanent else "delete_message"


def _item(message_id: str, outcome: Any) -> BatchItemResult:
    if isinstance(outcome, MailboxServiceError):
        return BatchItemResult(
            id=message_id,
            ok=False,
            error=ItemError(code=outcome.code, message=outcome.message),
        )
    summary = outcome if isinstance(outcome, MessageSummary) else None
    return BatchItemResult(id=message_id, ok=True, message=summary)


async def _resolved(looked: Lookups, changes: MessageUpdate) -> MessageUpdate:
    """The changes with the roles among their folders resolved."""
    if not changes.named_folders():
        return changes
    return with_roles_resolved(await looked.folders(), changes)


async def _listed(looked: Lookups, changes: MessageUpdate) -> None:
    """``404`` for a folder of the changes the account does not list."""
    if changes.named_folders():
        require_listed(await looked.folders(), changes)
