"""Sending tools: a new mail, a draft, each at once or through the
outbox, and the outbox itself. A send cannot be taken back."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import Field

from benethos_mailbox_common.values import canonical, secret

from ..rendering import answers
from ..rendering import mail as render
from ..rendering import outbox as render_outbox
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

UseOutbox = Annotated[
    bool,
    Field(
        description="Put it into the outbox instead of sending at once: the "
        "service keeps it as a draft and sends it in the background, trying "
        "again while the mail server is away, so it is not lost. The answer "
        "says it is queued, not sent"
    ),
]
SendAt = Annotated[
    datetime | None,
    Field(
        description="When to send it, ISO 8601 with a time zone, at most 30 "
        "days ahead. Puts it into the outbox"
    ),
]
JobId = Annotated[
    str,
    Field(
        description="A send of the outbox, by the job_id that send_message, "
        "send_draft or list_outbox answers"
    ),
]
OutboxState = Annotated[
    answers.OutboxJobState | None,
    Field(description="Only the sends in this state"),
]


def _idempotency_key(tool: str, account_id: str, arguments: Any) -> str:
    """The same call gives the same key: the service answers a repeat within
    24 hours with the first result instead of sending twice, with
    ``provider_unavailable`` where the first send may have gone out, and
    sends again only after a send that failed or was refused. Written as the
    service writes the fingerprint of a request (``canonical``): keys
    sorted, no spaces, ASCII."""
    call = canonical.canonical([tool, account_id, arguments])
    return "mcp-" + secret.digest(call)


async def send_message(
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
    outbox: UseOutbox = False,
    send_at: SendAt = None,
) -> answers.Sent:
    """Send a mail at once. It cannot be taken back. With original_id it
    answers or forwards that message. A reply without recipients goes to the
    original's Reply-To or sender. attachments attaches new files, by
    content, path or URL, attach_from those of other mail. A grant must
    allow it: list_accounts names them under `sending`, to whom and how many
    are left. Repeated within 24 hours, the same call sends again only after
    a failure, else it answers the first result, or an error if it may have
    gone out. Answers the id of the sent copy, where kept, and refused, the
    recipients the server did not take. With outbox or send_at it is queued.
    When a person should look first, use create_draft."""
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
    if outbox or send_at is not None:
        when = send_at.isoformat() if send_at else None
        key = _idempotency_key("queue_message", account_id, [body, when])
        queued = await client().queue_message(account_id, body, key, send_at)
        return render_outbox.queued(queued)
    key = _idempotency_key("send_message", account_id, body)
    return render.sent(await client().send_message(account_id, body, key))


async def send_draft(
    account_id: AccountId,
    draft_id: DraftId,
    outbox: UseOutbox = False,
    send_at: SendAt = None,
) -> answers.Sent:
    """Send a stored draft as it is. It cannot be taken back, and the draft
    is gone afterwards. Use it once a draft from create_draft or
    update_draft is right. For a mail that is no draft yet, send_message
    sends in one step. The same grants decide as there: list_accounts names
    them under `sending`. The same call repeated within 24 hours sends
    again only after a failure, else it answers the first result, or an
    error if it may have gone out. Answers the id of the copy in the sent
    folder where the account keeps one. With outbox or send_at it is
    queued and goes out in the background. A draft changed before then is
    not sent."""
    if outbox or send_at is not None:
        when = send_at.isoformat() if send_at else None
        key = _idempotency_key("queue_draft", account_id, [draft_id, when])
        queued = await client().queue_draft(account_id, draft_id, key, send_at)
        return render_outbox.queued(queued)
    key = _idempotency_key("send_draft", account_id, draft_id)
    return render.sent(await client().send_draft(account_id, draft_id, key))


async def list_outbox(
    account_id: AccountId,
    state: OutboxState = None,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> answers.Outbox:
    """List the sends of one account's outbox, newest first: those that wait
    and those that ended, with their state. Use it to learn whether a send
    queued by send_message or send_draft went out, or to find a job_id for
    cancel_send. A send in the state unknown is not sent again: ask the user
    to look whether it arrived."""
    return render_outbox.outbox(
        await client().list_outbox(account_id, state=state, limit=limit, cursor=cursor)
    )


async def cancel_send(account_id: AccountId, job_id: JobId) -> answers.OutboxJob:
    """Cancel one send of the outbox that still waits, by the job_id that
    send_message, send_draft or list_outbox answers. Its draft stays in the
    drafts folder. A send that goes out now or has ended, a cancelled one
    too, is refused. One whose earlier attempt may have gone out ends as
    unknown, not cancelled, and is not sent again. Needs `send` in the
    account's `can`."""
    return render_outbox.outbox_job(await client().cancel_send(account_id, job_id))


TOOLS = (
    # A repeated send within 24 hours sends nothing (Idempotency-Key). It is
    # still marked as not idempotent: after that time it sends again.
    changes(
        send_message,
        "Send a mail",
        "send",
        "send_message",
        destructive=True,
        idempotent=False,
    ),
    changes(
        send_draft,
        "Send a draft",
        "send",
        "send_draft",
        destructive=True,
        idempotent=False,
    ),
    reads(list_outbox, "List the outbox", "list_outbox", kind="send"),
    # Cancelling twice ends as it began: the send does not go out.
    changes(
        cancel_send,
        "Cancel a queued send",
        "send",
        "cancel_send",
        destructive=False,
        idempotent=True,
    ),
)
