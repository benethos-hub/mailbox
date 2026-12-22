"""The audit of administration (docs/mailbox-service/AUDIT.md): who signed in and who
changed users, tokens, roles, accounts and webhooks. One list, narrowed
by the filter bar."""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ....data.models import ActivityFilter, ActivityRecord
from ....domain.activity import audited
from ....domain.rights import Access
from ....errors import MailboxServiceError
from ...services import (
    Activities,
    get_accounts,
    get_roles,
    get_users,
    get_webhooks,
)
from ..deps import Viewer
from ..filters import Field, filter_bar, records_filter, user_names
from ..templates import PAGE_SIZE, page_links, render
from ..zone import zone_of

router = APIRouter()

OUTCOMES = {"done": "ok", "refused": "warn", "failed": "bad"}


def activity_choices() -> list[tuple[str, str]]:
    """Each area the audit keeps, then each of its names."""
    names = audited()
    areas = sorted({name.partition(".")[0] for name in names})
    return [(area, f"{area}, every one") for area in areas] + [(n, n) for n in names]


def record_pages(
    request: Request, caller: Access, records: Sequence[ActivityRecord]
) -> dict[str, str]:
    """The page of each record the rows name, while it exists and the
    caller may open it: a user, an account, a webhook or a role."""
    pages: dict[str, str] = {}
    for row in records:
        if row.record and row.record not in pages:
            page = _page_of(request, caller, row.record, row.activity)
            if page is not None:
                pages[row.record] = page
    return pages


def _page_of(
    request: Request, caller: Access, record: str, activity: str
) -> str | None:
    """A role has no prefix: its activity names it."""
    try:
        if record.startswith("usr_"):
            if record != caller.user_id:
                get_users(request).get_user(caller, record)
            else:
                get_users(request).own_user(caller)
            return f"/ui/users/{record}"
        if record.startswith("acc_"):
            get_accounts(request).get(caller, record)
            return f"/ui/accounts/{record}"
        if record.startswith("whk_"):
            get_webhooks(request).get_webhook(caller, record)
            return f"/ui/webhooks/{record}"
        if activity.partition(".")[2].startswith("role_"):
            get_roles(request).get_role(caller, record)
            return f"/ui/roles/{quote(record, safe='')}"
    except MailboxServiceError:
        return None
    return None


@router.get("/audit")
async def audit_page(
    request: Request, caller: Viewer, audit: Activities
) -> HTMLResponse:
    names = user_names(request, caller)
    bar = filter_bar(
        request,
        (
            Field("user", "Who", "select", sorted(names.items(), key=lambda n: n[1])),
            Field("activity", "Activity", "select", activity_choices()),
            Field("after", "From day", "date"),
            Field("before", "Before day", "date"),
        ),
        search=Field("record", "Record id"),
    )
    problem = ""
    try:
        matching = records_filter(
            ActivityFilter, bar, "activity", "record", zone=zone_of(request)
        )
    except ValueError as exc:
        matching, problem = None, f"Filter: {exc}"
    page = audit.list_activity(
        caller,
        limit=PAGE_SIZE,
        cursor=request.query_params.get("cursor"),
        matching=matching,
    )
    return render(
        request,
        "pages/audit.html",
        page="audit",
        bar=bar,
        problem=problem,
        records=page.items,
        record_pages=record_pages(request, caller, page.items),
        narrowed=bar.value("record"),
        days=audit.days,
        outcomes=OUTCOMES,
        user_pages=caller.allows("get_user"),
        pages=page_links(request, page.next_cursor),
    )
