"""Writing mail: a new message, a reply, a forward. It is sent at once or
saved as a draft. The form is ``mailform``."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from ....data.models import DraftMessage, OutgoingMessage
from ....domain.mailbox import MailboxService, answer_of
from ....domain.rights import Access
from ....errors import MailboxServiceError
from ...services import Mailbox
from ..deps import Actor, Viewer, account_of
from ..forms import text_of
from ..mailform import (
    ACTIONS,
    CLOSED,
    MESSAGE_FIELDS,
    ComposeError,
    addresses_text,
    answered_url,
    build,
    openable,
    queued_text,
    read_fields,
    reference_of,
    refuse_a_later_send,
    send_at_of,
    sent_text,
    show,
    show_again,
)
from ..navigation import mail_url, outbox_url
from ..templates import back
from ..zone import zone_of

router = APIRouter()


@router.get("/accounts/{account_id}/compose")
async def compose(
    request: Request, caller: Viewer, account_id: str, mailbox: Mailbox
) -> HTMLResponse:
    account = account_of(request, caller, account_id)
    values = dict.fromkeys(MESSAGE_FIELDS, "")
    original = None
    wanted = request.query_params.get("original")
    action = request.query_params.get("action", "")
    if wanted and action in ACTIONS:
        original = await mailbox.get_message(caller, account_id, wanted)
        # The fields as the service fills them, so the form shows who
        # gets the answer and what it is called.
        answer = answer_of(original, action, account.email)
        values.update(
            original=wanted,
            action=action,
            forward_as="inline",
            list=request.query_params.get("list", ""),
            to=addresses_text(answer.to),
            cc=addresses_text(answer.cc),
            subject=answer.subject,
        )
    return await show(request, caller, account, values, original=original)


@router.post("/accounts/{account_id}/compose")
async def compose_submit(
    request: Request, caller: Actor, account_id: str, mailbox: Mailbox
) -> Response:
    # The form is closed when the answer is made, its uploads with it, on
    # every path: Starlette closes a form only when asked to.
    async with request.form() as form:
        return await _compose(request, caller, account_id, mailbox, form)


async def _compose(
    request: Request,
    caller: Access,
    account_id: str,
    mailbox: MailboxService,
    form: FormData,
) -> Response:
    account = account_of(request, caller, account_id)
    try:
        refuse_a_later_send(form)
        fields = {**await read_fields(form), "reference": reference_of(form)}
        if form.get("do") == "queue":
            job = await mailbox.outgoing.queue_message(
                caller,
                account_id,
                build(OutgoingMessage, fields),
                send_at_of(form, zone_of(request)),
                text_of(form, "idempotency_key", strip=False) or None,
            )
            return back(
                request, outbox_url(account_id), queued_text(job, zone_of(request))
            )
        if form.get("do") == "send":
            result = await mailbox.outgoing.send_message(
                caller,
                account_id,
                build(OutgoingMessage, fields),
                text_of(form, "idempotency_key", strip=False) or None,
            )
            answered = answered_url(
                account_id,
                {
                    key: text_of(form, key, strip=False)
                    for key in ("original", "action", "list")
                },
            )
            return back(request, answered or mail_url(account_id), sent_text(result))
        saved = await mailbox.outgoing.create_draft(
            caller, account_id, build(DraftMessage, fields)
        )
    except (ComposeError, MailboxServiceError) as exc:
        return await show_again(request, caller, account, form, exc)
    here = f"/ui/accounts/{account_id}/drafts"
    if await openable(request, caller, account_id, [saved]):
        return back(request, f"{here}/{saved.id}", "Draft saved.")
    if not caller.allows("list_drafts", account_id):
        here = f"/ui/accounts/{account_id}/compose"
    return back(request, here, f"Draft saved. {CLOSED}")
