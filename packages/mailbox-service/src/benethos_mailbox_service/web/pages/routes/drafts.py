"""Drafts: the list, and one draft in the mail form to save, send or
delete.

A draft is replaced as a whole. Its attachments stay, less those ticked
to drop, and a reply or forward keeps its link to the original with
``quote: false``: the text holds the quote already. A draft sent
unchanged is not replaced at all.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from ....data.models import DraftMessage, Message
from ....domain.mailbox import MailboxService
from ....domain.rights import Access
from ....errors import MailboxServiceError
from ...services import Mailbox
from ..deps import Actor, Viewer, account_of
from ..forms import text_of
from ..mailform import (
    ComposeError,
    addresses_text,
    build,
    message_if_readable,
    openable,
    original_of,
    queued_text,
    read_fields,
    refuse_a_later_send,
    send_at_of,
    sent_text,
    show,
    show_again,
)
from ..navigation import mail_trail, mail_url, outbox_url
from ..rights import mail_rights
from ..templates import PAGE_SIZE, back, page_links, render
from ..zone import zone_of
from .outbox import waiting_sends

router = APIRouter()


@router.get("/accounts/{account_id}/drafts")
async def drafts(
    request: Request, caller: Viewer, account_id: str, mailbox: Mailbox
) -> HTMLResponse:
    account = account_of(request, caller, account_id)
    page = await mailbox.outgoing.list_drafts(
        caller, account_id, limit=PAGE_SIZE, cursor=request.query_params.get("cursor")
    )
    return render(
        request,
        "pages/drafts.html",
        page="accounts",
        account=account,
        trail=[*mail_trail(caller, account), ("Drafts", None)],
        messages=page.items,
        pages=page_links(request, page.next_cursor),
        fields={},
        emails=None,
        open_as="drafts",
        addressed=True,
        # A draft that waits in the outbox says so, with its time.
        queued=waiting_sends(caller, account_id, mailbox),
        closed={m.id for m in page.items}
        - await openable(request, caller, account_id, page.items),
        selectable=False,
        can=mail_rights(account),
    )


def _stored_values(stored: Message) -> dict[str, str]:
    return {
        "to": addresses_text(stored.to),
        "cc": addresses_text(stored.cc),
        "bcc": addresses_text(stored.bcc),
        "subject": stored.subject or "",
        "text": stored.text_body or "",
        "html": stored.html_body or "",
    }


@router.get("/accounts/{account_id}/drafts/{draft_id}")
async def draft(
    request: Request, caller: Viewer, account_id: str, draft_id: str, mailbox: Mailbox
) -> HTMLResponse:
    account = account_of(request, caller, account_id)
    stored = await mailbox.get_message(caller, account_id, draft_id)
    return await show(
        request,
        caller,
        account,
        _stored_values(stored),
        draft_id=draft_id,
        stored=stored,
        original=await original_of(request, caller, account_id, stored),
        waiting=waiting_sends(caller, account_id, mailbox).get(draft_id),
    )


def _kept(stored: Message, form: FormData) -> list[str]:
    """The ids of the draft's attachments that stay."""
    dropped = set(form.getlist("drop"))
    return [a.id for a in stored.attachments if a.id not in dropped]


@router.post("/accounts/{account_id}/drafts/{draft_id}")
async def draft_submit(
    request: Request, caller: Actor, account_id: str, draft_id: str, mailbox: Mailbox
) -> Response:
    """Save the draft, save and send it, or delete it. The form is closed
    when the answer is made, its uploads with it, on every path."""
    async with request.form() as form:
        return await _submit(request, caller, account_id, draft_id, mailbox, form)


async def _submit(
    request: Request,
    caller: Access,
    account_id: str,
    draft_id: str,
    mailbox: MailboxService,
    form: FormData,
) -> Response:
    account = account_of(request, caller, account_id)
    doing = str(form.get("do") or "save")
    stored: Message | None = None
    # The draft's id from here on: a provider may store a replaced draft
    # under a new one (Microsoft, JMAP).
    current = draft_id
    kept = False
    try:
        if doing == "delete":
            await mailbox.outgoing.delete_draft(caller, account_id, draft_id)
            return back(request, f"/ui/accounts/{account_id}/drafts", "Draft deleted.")
        stored = await mailbox.get_message(caller, account_id, draft_id)
        refuse_a_later_send(form)
        fields = await read_fields(form)
        if stored.reference is not None:
            fields["reference"] = stored.reference.model_copy(update={"quote": False})
        # A draft sent as it is stored is not stored again (the domain).
        saved = await mailbox.outgoing.update_draft(
            caller,
            account_id,
            draft_id,
            build(DraftMessage, fields),
            keep_attachments=_kept(stored, form),
        )
        current, kept = saved.id, True
        if doing == "queue":
            job = await mailbox.outgoing.queue_draft(
                caller,
                account_id,
                current,
                send_at_of(form, zone_of(request)),
                text_of(form, "idempotency_key", strip=False) or None,
            )
            return back(
                request, outbox_url(account_id), queued_text(job, zone_of(request))
            )
        if doing != "send":
            return back(
                request, f"/ui/accounts/{account_id}/drafts/{current}", "Draft saved."
            )
        result = await mailbox.outgoing.send_draft(
            caller,
            account_id,
            current,
            text_of(form, "idempotency_key", strip=False) or None,
        )
    except (ComposeError, MailboxServiceError) as exc:
        if kept:
            # Saved, then not sent: the form goes on with the draft as it is
            # now, its files among it.
            stored = await message_if_readable(request, caller, account_id, current)
        return await show_again(
            request,
            caller,
            account,
            form,
            exc,
            draft_id=current,
            stored=stored,
            saved=kept,
        )
    return back(request, mail_url(account_id), sent_text(result))
