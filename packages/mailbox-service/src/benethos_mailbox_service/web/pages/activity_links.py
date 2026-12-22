"""What the pages that list activities share: the tag of an outcome and
the page of the record an activity names."""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import quote

from fastapi import Request

from ...data.models import ActivityRecord
from ...domain.rights import Access
from ...errors import MailboxServiceError
from ..services import get_accounts, get_roles, get_users, get_webhooks

OUTCOMES = {"done": "ok", "refused": "warn", "failed": "bad"}


def record_pages(
    request: Request, caller: Access, records: Sequence[ActivityRecord]
) -> dict[str, str]:
    """The page of each record and each user the rows name, while it exists
    and the caller may open it: a user, an account, a webhook or a role."""
    pages: dict[str, str] = {}
    named = [(row.record, row.activity) for row in records if row.record]
    named += [(row.user_id, row.activity) for row in records if row.user_id]
    for record, activity in dict.fromkeys(named):
        if record in pages:
            continue
        page = _page_of(request, caller, record, activity)
        if page is not None:
            pages[record] = page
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
