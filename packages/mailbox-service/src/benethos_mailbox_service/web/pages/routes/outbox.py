"""The outbox of one account: the sends waiting in it or ended, and
cancelling one that waits. A send is put in from the mail form."""

from __future__ import annotations

from typing import get_args

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from ....data.models import Capability, OutboxJob, OutboxState
from ....domain.mailbox import MailboxService
from ....domain.rights import Access
from ....errors import MailboxServiceError
from ...services import Mailbox
from ..deps import Actor, Viewer, account_of
from ..filters import Field, filter_bar
from ..navigation import mail_trail, outbox_url
from ..refusals import in_page_words
from ..rights import mail_rights
from ..templates import PAGE_SIZE, back, page_links, render
from ..words import word

router = APIRouter()

STATES: tuple[OutboxState, ...] = get_args(OutboxState)
# The states as the filter offers them.
_STATES = tuple((state, word("outbox_state", state)) for state in STATES)

# The sends a page of drafts names: those that wait for their time.
_WAITING = 100


def waiting_sends(
    caller: Access, account_id: str, mailbox: MailboxService
) -> dict[str, OutboxJob]:
    """The sends of the account that wait in the outbox, by their draft,
    for Drafts to name. None where the caller may not see the outbox."""
    try:
        page = mailbox.outgoing.jobs.list_outbox(
            caller, account_id, limit=_WAITING, cursor=None, state="queued"
        )
    except MailboxServiceError:
        return {}
    return {job.draft_id: job for job in page.items}


async def _subjects(
    caller: Access, account_id: str, mailbox: MailboxService, can_drafts: bool
) -> dict[str, str]:
    """The subjects of the account's drafts, by id, read with one call of
    the list, for the outbox to name each send by its draft. None where
    the drafts cannot be read now."""
    if not can_drafts:
        return {}
    try:
        page = await mailbox.outgoing.list_drafts(
            caller, account_id, limit=PAGE_SIZE, cursor=None
        )
    except MailboxServiceError:
        return {}
    return {m.id: m.subject or "(no subject)" for m in page.items}


@router.get("/accounts/{account_id}/outbox")
async def outbox(
    request: Request, caller: Viewer, account_id: str, mailbox: Mailbox
) -> HTMLResponse:
    account = account_of(request, caller, account_id)
    bar = filter_bar(request, (Field("state", "State", "select", _STATES),))
    given = bar.value("state")
    state = next((s for s in STATES if s == given), None)
    # A state of no such name lists everything, and says so beside the bar.
    problem = "Filter: no such state" if given and state is None else ""
    jobs = mailbox.outgoing.jobs
    page = jobs.list_outbox(
        caller,
        account_id,
        limit=PAGE_SIZE,
        cursor=request.query_params.get("cursor"),
        state=state,
    )
    keeps_drafts = Capability.DRAFTS in account.capabilities
    can_drafts = mail_rights(account)["drafts"]
    return render(
        request,
        "pages/outbox.html",
        page="accounts",
        account=account,
        trail=[*mail_trail(caller, account), ("Outbox", None)],
        jobs=page.items,
        state=state,
        bar=bar,
        problem=problem,
        pages=page_links(request, page.next_cursor),
        can_cancel_any=caller.allows("update_account", account_id),
        can_cancel_own=caller.allows("cancel_send", account_id),
        me_id=caller.user_id,
        retry_hours=mailbox.outgoing.outbox.retry_hours,
        # The outbox keeps each send as a draft: none without drafts.
        keeps_drafts=keeps_drafts,
        can=mail_rights(account),
        # Each send named by the subject of its draft, which it links.
        subjects=await _subjects(
            caller, account_id, mailbox, can_drafts and keeps_drafts
        ),
    )


@router.post("/accounts/{account_id}/outbox/{job_id}/cancel")
async def cancel(
    request: Request, caller: Actor, account_id: str, job_id: str, mailbox: Mailbox
) -> Response:
    try:
        mailbox.outgoing.jobs.cancel_send(caller, account_id, job_id)
    except MailboxServiceError as exc:
        return back(request, outbox_url(account_id), error=in_page_words(exc.message))
    return back(request, outbox_url(account_id), "Cancelled. Its draft stays.")
