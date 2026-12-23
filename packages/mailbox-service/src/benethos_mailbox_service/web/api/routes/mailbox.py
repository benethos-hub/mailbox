"""The messages of one account. Its folders, sending, changes and drafts
are routers of their own.

Two routers, since the routes keep the order of the OpenAPI document:
``router`` stands before sending, ``after_drafts`` after the drafts.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from ....data.models import (
    BatchResult,
    Message,
    MessageBatch,
    MessageIds,
    MessageSummaries,
    MessageSummary,
    MessageUpdate,
    Page,
    Thread,
    ThreadSummary,
)
from ...responses import DOWNLOAD_ANSWER, download
from ...urls import link_url
from ..deps import Caller, Limit, Links, Mailbox, Search
from ..schemas import AttachmentLink, LinkRequest

router = APIRouter(prefix="/accounts/{account_id}", tags=["mailbox"])
after_drafts = APIRouter(prefix="/accounts/{account_id}", tags=["mailbox"])


@router.get("/messages")
async def list_messages(
    account_id: str,
    caller: Caller,
    mailbox: Mailbox,
    search: Search,
    folder: Annotated[
        str | None,
        Query(
            description=(
                "A folder id, or a role such as inbox. Left out: the inbox. "
                "The role all lists every folder but the trash and junk, and "
                "answers 501 on an account without such a folder."
            )
        ),
    ] = None,
    limit: Limit = 50,
    cursor: str | None = None,
) -> Page[MessageSummary]:
    """Newest first. The search parameters narrow the list together."""
    return await mailbox.list_messages(
        caller,
        account_id,
        folder_id=folder,
        search=search,
        limit=limit,
        cursor=cursor,
    )


@router.get("/messages/{message_id}")
async def get_message(
    account_id: str, message_id: str, caller: Caller, mailbox: Mailbox
) -> Message:
    return await mailbox.get_message(caller, account_id, message_id)


@router.post("/messages/summaries")
async def get_message_summaries(
    account_id: str, wanted: MessageIds, caller: Caller, mailbox: Mailbox
) -> MessageSummaries:
    """The summaries of up to 100 messages named by id, as a list shows
    them, in the order of the request. Reads only. An id that is unknown,
    gone or out of the caller's reach is left out, the same for each:
    compare the ids to see which."""
    found = await mailbox.get_message_summaries(caller, account_id, wanted.ids)
    return MessageSummaries(items=found)


@router.patch("/messages/{message_id}")
async def update_message(
    account_id: str,
    message_id: str,
    changes: MessageUpdate,
    caller: Caller,
    mailbox: Mailbox,
) -> MessageSummary:
    """Mark read or unread, star, set keywords, move. Fields left out stay.
    A move into the trash or a folder below it needs `delete_message` as
    well. No change puts a message into the drafts folder: that answers
    `400`."""
    return await mailbox.update_message(caller, account_id, message_id, changes)


@router.get("/threads")
async def list_threads(
    account_id: str,
    caller: Caller,
    mailbox: Mailbox,
    folder: Annotated[str, Query(description="A folder id, or a role such as inbox.")],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: str | None = None,
) -> Page[ThreadSummary]:
    """The threads of a folder, newest first. Each is listed where its
    newest message in the folder is, with what the caller may see of the
    whole thread. A page is a page of the folder's messages, so it may hold
    fewer threads than `limit`. A later page leaves out what an earlier
    one listed. In a folder that is not filed by date, such as an IMAP
    archive filled by moving mail, a thread can come again on a later
    page: go by the thread id. A message the service has no thread for yet (IMAP) is a
    thread of its own under the message's id. POP3 answers `501`."""
    return await mailbox.list_threads(
        caller, account_id, folder_id=folder, limit=limit, cursor=cursor
    )


@router.get("/threads/{thread_id}")
async def get_thread(
    account_id: str, thread_id: str, caller: Caller, mailbox: Mailbox
) -> Thread:
    """A thread with its messages in every folder, oldest first, those the
    caller may see. A message names its thread in `thread_id`. The id of a
    message listed as a thread of its own finds it alone, or the thread
    it is in now. A longer thread lists its newest messages and says
    `truncated`. POP3 answers `501`."""
    return await mailbox.get_thread(caller, account_id, thread_id)


@after_drafts.post("/messages/batch")
async def batch_messages(
    account_id: str, batch: MessageBatch, caller: Caller, mailbox: Mailbox
) -> BatchResult:
    """One action for up to 100 messages, with a result per id. Needs the
    right of the single operation too: `update_message`, `delete_message`
    or, with `permanent`, `delete_message_permanent`. An update that
    moves into the trash or a folder below it needs `delete_message` as
    well. No update puts a message into the drafts folder."""
    return await mailbox.batch_messages(caller, account_id, batch)


@after_drafts.delete("/messages/{message_id}", status_code=204)
async def delete_message(
    account_id: str,
    message_id: str,
    caller: Caller,
    mailbox: Mailbox,
    permanent: Annotated[
        bool,
        Query(
            description=(
                "Delete for good instead of moving into the trash. Needs the "
                "right `delete_message_permanent` (`mail.delete`)."
            )
        ),
    ] = False,
) -> None:
    """Into the trash. A message already there answers `409`: delete it
    with `permanent=true`."""
    await mailbox.delete_message(caller, account_id, message_id, permanent)


@after_drafts.get(
    "/messages/{message_id}/raw",
    response_class=Response,
    responses={200: {"content": {"message/rfc822": {}}, "description": "RFC 822"}},
)
async def get_message_raw(
    account_id: str, message_id: str, caller: Caller, mailbox: Mailbox
) -> Response:
    raw = await mailbox.get_raw(caller, account_id, message_id)
    return Response(content=raw, media_type="message/rfc822")


@after_drafts.get(
    "/messages/{message_id}/attachments/{attachment_id}",
    response_class=Response,
    responses={200: DOWNLOAD_ANSWER},
)
async def get_attachment(
    account_id: str,
    message_id: str,
    attachment_id: str,
    caller: Caller,
    mailbox: Mailbox,
) -> Response:
    attachment = await mailbox.get_attachment(
        caller, account_id, message_id, attachment_id
    )
    return download(
        attachment.data,
        attachment.filename or attachment_id,
        attachment.content_type,
        attachment.charset,
    )


@after_drafts.post(
    "/messages/{message_id}/attachments/{attachment_id}/links", status_code=201
)
async def share_attachment(
    account_id: str,
    message_id: str,
    attachment_id: str,
    request: Request,
    caller: Caller,
    links: Links,
    options: LinkRequest | None = None,
) -> AttachmentLink:
    """A link to the attachment, for another service that fetches the file
    itself: once, with GET and no token, until `expires_at`. Needs
    `get_attachment` and `share_attachment`, and an API token or a
    connected app. The link belongs to the token, or to the user and the
    app, and ends with the connection: when it is used, the token or the
    connection and its user must still act and hold both rights on the
    message. Whoever holds the URL fetches the file, so it goes to that
    service alone."""
    shared = await links.share(
        caller,
        account_id,
        message_id,
        attachment_id,
        options.expires_in if options is not None else None,
    )
    return AttachmentLink(
        url=link_url(request, shared.secret),
        expires_at=shared.expires_at,
        content_type=shared.content_type,
        size=shared.size,
        filename=shared.filename,
    )
