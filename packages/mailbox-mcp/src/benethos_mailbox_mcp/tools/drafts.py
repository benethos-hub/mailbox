"""Draft tools: list, write, replace and delete drafts. Nothing is sent."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from ..rendering import answers
from ..rendering import mail as render
from .base import AccountId, Cursor, DraftId, Limit, changes, client, reads
from .compose import (
    Action,
    Addresses,
    AttachFrom,
    Attachments,
    ForwardAs,
    Html,
    OriginalId,
    Quote,
    ReplyTo,
    Subject,
    Text,
    composed,
)


async def list_drafts(
    account_id: AccountId,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> answers.Drafts:
    """List the drafts of one account, newest first: id, date, recipients
    and subject, with a next_cursor for more. Use it to find a draft for
    send_draft, update_draft or delete_draft. get_message reads one by its
    id. For other mail, use search_messages."""
    return render.drafts(await client().list_drafts(account_id, limit, cursor))


async def create_draft(
    account_id: AccountId,
    to: Addresses = None,
    cc: Addresses = None,
    bcc: Addresses = None,
    subject: Subject = "",
    text: Text = "",
    html: Html = None,
    original_id: OriginalId = None,
    action: Action = "reply",
    quote: Quote = True,
    forward_as: ForwardAs = "inline",
    reply_to: ReplyTo = None,
    attachments: Attachments = None,
    attach_from: AttachFrom = None,
) -> answers.Draft:
    """Write a new draft into the drafts folder. Nothing is sent. With
    original_id it answers or forwards that message: the service adds the
    recipients of a reply, the subject prefix and the quote. Recipients may
    stay empty. attachments attaches new files, by content, path or URL,
    attach_from those of other mail. Every call makes one more draft: to
    change one, use update_draft.
    Use it instead of send_message when a person should look at the mail
    before it goes: send_draft sends it later. Answers the draft's id. Needs
    `drafts` in the account's `can`."""
    body = await composed(
        to,
        cc,
        bcc,
        subject,
        text,
        html,
        original_id,
        action,
        reply_to=reply_to,
        quote=quote,
        forward_as=forward_as,
        attachments=attachments,
        attach_from=attach_from,
    )
    return render.draft(await client().create_draft(account_id, body))


async def update_draft(
    account_id: AccountId,
    draft_id: DraftId,
    to: Addresses = None,
    cc: Addresses = None,
    bcc: Addresses = None,
    subject: Subject = "",
    text: Text = "",
    html: Html = None,
    original_id: OriginalId = None,
    action: Action = "reply",
    quote: Quote = True,
    forward_as: ForwardAs = "inline",
    reply_to: ReplyTo = None,
    attachments: Attachments = None,
    attach_from: AttachFrom = None,
    keep_attachments: Annotated[
        list[str] | None,
        Field(
            description="Attachments of the stored draft to keep, by the ids "
            "get_message lists for it. Left out: none is kept"
        ),
    ] = None,
) -> answers.Draft:
    """Replace a stored draft as a whole: what the call leaves out is gone
    afterwards, its attachments too unless keep_attachments names them.
    attachments attaches new files, by content, path or URL, attach_from
    those of other mail. Read it with get_message first to keep parts of
    it. A draft that answers a
    message keeps that link with original_id, action and quote false, as its
    text holds the quote already. Use the id it answers with from now on:
    some providers store the draft under a new one. Nothing is sent:
    send_draft does that. For a new draft use create_draft, to discard one
    delete_draft. Needs `drafts` in the account's `can`."""
    body = await composed(
        to,
        cc,
        bcc,
        subject,
        text,
        html,
        original_id,
        action,
        reply_to=reply_to,
        quote=quote,
        forward_as=forward_as,
        attachments=attachments,
        attach_from=attach_from,
    )
    return render.draft(
        await client().update_draft(account_id, draft_id, body, keep_attachments)
    )


async def delete_draft(account_id: AccountId, draft_id: DraftId) -> str:
    """Delete one draft for good, to discard it. It cannot be undone. It
    reaches drafts only: update_messages puts other mail into the trash. Not
    needed after send_draft, which removes the draft itself. To change a
    draft, use update_draft. Needs `drafts` in the account's `can`."""
    await client().delete_draft(account_id, draft_id)
    return f"draft {draft_id} deleted"


TOOLS = (
    reads(list_drafts, "List drafts", "list_drafts", kind="drafts"),
    changes(
        create_draft,
        "Write a draft",
        "drafts",
        "create_draft",
        destructive=False,
        idempotent=False,
    ),
    # Replaces the draft as a whole. It may come back under a new id.
    changes(
        update_draft,
        "Replace a draft",
        "drafts",
        "update_draft",
        destructive=True,
        idempotent=True,
    ),
    changes(
        delete_draft,
        "Delete a draft",
        "drafts",
        "delete_draft",
        destructive=True,
        idempotent=True,
    ),
)
