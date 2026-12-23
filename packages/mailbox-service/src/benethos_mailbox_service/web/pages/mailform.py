"""The mail form, shared by writing and by drafts: its fields read into a
message, and the form shown, again with what was typed when it failed.

A failed form is shown again, not redirected: a redirect would lose the
text. Each time the form is shown it gets a new idempotency key, so a
second click on Send returns the first result, or says the first may
have gone out, instead of sending twice.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Collection, Sequence
from datetime import datetime, tzinfo
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from starlette.datastructures import FormData, UploadFile

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.mail import addresses
from benethos_mailbox_common.times import shown, typed
from benethos_mailbox_common.values import secret

from ...common.media import OCTET_STREAM, media_type
from ...data.models import (
    ATTACHMENT_TYPE,
    Account,
    Address,
    Capability,
    DraftMessage,
    Message,
    MessageReference,
    MessageSummary,
    OutboxJob,
    OutgoingAttachment,
    Recipient,
    SendResult,
)
from ...domain.rights import Access
from ...errors import MailboxServiceError
from ..errors import status_of
from ..services import get_mailbox
from .bodies import body_of
from .forms import FormError, first_problem, model_of, text_of, texts_of
from .navigation import mail_trail, message_url
from .refusals import in_page_words
from .session import Left, leave_here
from .templates import render

ACTIONS = ("reply", "reply_all", "forward")
ADDRESS_FIELDS = ("to", "cc", "bcc")
TEXT_FIELDS = ("subject", "text", "html")
MESSAGE_FIELDS = (*ADDRESS_FIELDS, *TEXT_FIELDS)


class ComposeError(FormError):
    """What the form holds is not a message yet."""


def addresses_text(values: Sequence[Address | Recipient]) -> str:
    """Addresses as the form shows them, a name quoted, so they come
    back as they were."""
    return ", ".join(addresses.readable(a.name, a.email, quoted=True) for a in values)


def recipients(field: str, value: str) -> list[Recipient]:
    """``Name <a@example.org>, b@example.org``. A semicolon separates too."""
    found = []
    for address in addresses.parsed(value):
        try:
            found.append(Recipient(email=address.email, name=address.name))
        except ValidationError:
            shown = address.email or value.strip()
            raise ComposeError(
                f"{field.capitalize()}: {shown} is not an address", field
            ) from None
    return found


def uploads(form: FormData) -> list[UploadFile]:
    """The files chosen in the form."""
    return [
        u
        for u in form.getlist("attachments")
        if isinstance(u, UploadFile) and u.filename
    ]


async def read_fields(form: FormData) -> dict[str, Any]:
    """The message fields of a submitted form."""
    fields: dict[str, Any] = {
        field: recipients(field, text_of(form, field, strip=False))
        for field in ADDRESS_FIELDS
    }
    fields["subject"] = " ".join(text_of(form, "subject", strip=False).split())
    fields["text"] = text_of(form, "text", strip=False) or None
    fields["html"] = text_of(form, "html") or None
    fields["attachments"] = [await _attached(upload) for upload in uploads(form)]
    return fields


async def _attached(upload: UploadFile) -> OutgoingAttachment:
    """A chosen file. The browser names its type, not the person: one a
    mail cannot carry is sent as plain bytes. What else is wrong with the
    file raises a ``ComposeError``."""
    kind = media_type((upload.content_type or "").partition(";")[0].strip())
    try:
        return OutgoingAttachment(
            filename=upload.filename or "attachment",
            content_type=kind if re.match(ATTACHMENT_TYPE, kind) else OCTET_STREAM,
            data=base64.b64encode(await _read(upload)),
        )
    except ValidationError as exc:
        said = first_problem(exc, {"filename": "Name of an attached file"})
        raise ComposeError(said, field="attachments") from None


async def _read(upload: UploadFile) -> bytes:
    """The bytes of a chosen file, its temporary file closed after."""
    try:
        return await upload.read()
    finally:
        await upload.close()


def reference_of(form: FormData) -> MessageReference | None:
    """The message a new mail answers or forwards, from the form."""
    original = text_of(form, "original", strip=False)
    action = text_of(form, "action", strip=False)
    if not original or action not in ACTIONS:
        return None
    forward_as = "attachment" if form.get("forward_as") == "attachment" else "inline"
    return MessageReference(message_id=original, action=action, forward_as=forward_as)


def build(model: type[DraftMessage], fields: dict[str, Any]) -> Any:
    """``model`` from the fields. What is wrong raises a ``ComposeError``."""
    return model_of(model, fields, error=ComposeError)


# Send with a time in Send at: the time is for Put in outbox.
LATER_SEND = (
    "Send sends at once, and the time in Send at is for Put in outbox. "
    "Choose Put in outbox, or empty Send at to send now."
)


def refuse_a_later_send(form: FormData) -> None:
    """Send with a time typed in Send at comes back naming Put in outbox,
    not sent at once: whoever typed a time meant a later send."""
    if form.get("do") == "send" and text_of(form, "send_at"):
        raise ComposeError(LATER_SEND, field="send_at")


def send_at_of(form: FormData, zone: tzinfo) -> datetime | None:
    """The time asked for in the field ``send_at``, read in the page's
    ``zone``, None when empty: the form names the zone beside the field.
    A time the zone skips at a clock change is refused."""
    given = text_of(form, "send_at")
    if not given:
        return None
    try:
        return typed.typed_time(given, zone)
    except typed.NotATimeError:
        raise ComposeError("Send at: not a date and time", "send_at") from None
    except typed.NoSuchTimeError as skipped:
        raise ComposeError(f"Send at: {skipped}", "send_at") from None


def queued_text(job: OutboxJob, zone: tzinfo) -> str:
    when = "" if job.send_at is None else f" for {shown.to_minute(job.send_at, zone)}"
    return f"In the outbox{when}. It goes out in the background."


def sent_text(result: SendResult) -> str:
    refused = f" Refused: {', '.join(result.refused)}." if result.refused else ""
    return f"Sent.{refused}"


# The heading of a reply or forward, by its action.
ACTION_NAMES = {"reply": "Reply", "reply_all": "Reply to all", "forward": "Forward"}


def answered_url(account_id: str, values: dict[str, str]) -> str | None:
    """The page of the message a new reply or forward answers, with the
    list it was opened from. None for a new message."""
    original = values.get("original")
    if not original or values.get("action") not in ACTIONS:
        return None
    return message_url(account_id, original, values.get("list") or None)


async def show(
    request: Request,
    caller: Access,
    account: Account,
    values: dict[str, str],
    *,
    draft_id: str | None = None,
    original: Message | None = None,
    stored: Message | None = None,
    refused: bool = False,
    status_code: int = 200,
    waiting: OutboxJob | None = None,
    dropped: Collection[str] = (),
    saved: bool = False,
) -> HTMLResponse:
    """The form with ``values``, and for a stored draft with its id.
    ``waiting``: the send of the outbox the draft waits as. ``refused``:
    it comes back with what ``show_again`` left for it. ``dropped``: the
    ids of the attachments ticked to be removed. ``saved``: the draft
    holds what was typed already, its files with it."""
    account_id = account.id
    # What the draft answers: a stored one says it, a new one's form.
    verb = (
        stored.reference.action
        if stored is not None and stored.reference is not None
        else values.get("action", "")
    )
    action_name = ACTION_NAMES.get(verb, "")
    # The caller's rights and what the account can do together: an account
    # without SEND offers no send, whatever the caller may.
    can_send = ("send_draft" if draft_id else "send_message") in account.operations
    return render(
        request,
        "pages/compose.html",
        page="accounts",
        status_code=status_code,
        account=account,
        verb=verb,
        action_name=action_name,
        title="Draft" if draft_id else (action_name or "New message"),
        trail=[
            *mail_trail(caller, account),
            *([("Drafts", f"/ui/accounts/{account_id}/drafts")] if draft_id else []),
        ],
        values=values,
        draft_id=draft_id,
        original=original,
        # The original's text, in a fold under what it answers.
        original_text=(
            (await body_of(request, caller, account_id, original)).text
            if original is not None
            else ""
        ),
        # A reply or forward goes back to its message and the list of it.
        back_to=answered_url(account_id, values),
        # A stored draft: its attachments, and what it answers.
        stored=stored,
        waiting=waiting,
        refused=refused,
        dropped=set(dropped),
        saved=saved,
        # A new key each time the form is shown: a retry of this form, and
        # only that, is the same send.
        idempotency_key=secret.token(secret.SHORT),
        can_send=can_send,
        can_save=caller.allows(
            "update_draft" if draft_id else "create_draft", account_id
        ),
        can_delete=draft_id is not None and caller.allows("delete_draft", account_id),
        # The outbox keeps the mail as a draft: whoever may send may queue,
        # on an account that keeps drafts.
        can_queue=can_send and Capability.DRAFTS in account.capabilities,
    )


async def show_again(
    request: Request,
    caller: Access,
    account: Account,
    form: FormData,
    exc: ComposeError | MailboxServiceError,
    draft_id: str | None = None,
    stored: Message | None = None,
    saved: bool = False,
) -> HTMLResponse:
    """The form again, as it was sent, with what went wrong. Files chosen
    must be chosen again, since a browser cannot be handed files, unless
    ``saved`` says that the draft ``stored`` holds them."""
    said = redact.redact(in_page_words(exc.message))
    leave_here(request, Left(error=said, field=exc.field))
    values = {
        key: text_of(form, key, strip=False)
        for key in (
            *MESSAGE_FIELDS,
            "original",
            "action",
            "forward_as",
            "send_at",
            "list",
        )
    }
    original = None
    if values["original"] and values["action"] in ACTIONS:
        original = await message_if_readable(
            request, caller, account.id, values["original"]
        )
    if original is None:
        original = await original_of(request, caller, account.id, stored)
    return await show(
        request,
        caller,
        account,
        values,
        draft_id=draft_id,
        original=original,
        stored=stored,
        refused=True,
        dropped=texts_of(form, "drop"),
        saved=saved,
        status_code=status_of(exc) if isinstance(exc, MailboxServiceError) else 400,
    )


async def original_of(
    request: Request, caller: Access, account_id: str, stored: Message | None
) -> Message | None:
    """The message a draft answers or forwards, if it can still be read."""
    if stored is None or stored.reference is None:
        return None
    return await message_if_readable(
        request, caller, account_id, stored.reference.message_id
    )


async def message_if_readable(
    request: Request, caller: Access, account_id: str, message_id: str
) -> Message | None:
    """The message as stored now, None if the caller cannot read it."""
    try:
        return await get_mailbox(request).get_message(caller, account_id, message_id)
    except MailboxServiceError:
        return None


# Beside "Draft saved." where the caller may not open it.
CLOSED = "You cannot open it here: that takes the right to read mail in its folder."


async def openable(
    request: Request, caller: Access, account_id: str, drafts: Sequence[MessageSummary]
) -> set[str]:
    """The ids of the ``drafts`` the caller may open in the form. Writing a
    draft takes the right ``drafts`` alone, opening one the right to read
    mail in its folder (decided 2026-12-23). Of drafts in the same folders
    one is asked."""
    if not caller.allows("get_message", account_id):
        return set()
    if caller.folder_scopes("get_message", account_id) is None:
        return {draft.id for draft in drafts}
    reads: dict[frozenset[str], bool] = {}
    for draft in drafts:
        place = frozenset(draft.folder_ids)
        if place not in reads:
            found = await message_if_readable(request, caller, account_id, draft.id)
            reads[place] = found is not None
    return {draft.id for draft in drafts if reads[frozenset(draft.folder_ids)]}
