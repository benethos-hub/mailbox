"""Messages, changes and sends across accounts."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from ....data.models import ChangePage, FolderRole, MessagePage, Page, SendRecord
from ..deps import Caller, Limit, Mailbox, Search, SendSearch, Since
from ..errors import CHANGES_ERRORS

# The accounts a list across accounts reads.
AccountIds = Annotated[
    list[str] | None,
    Query(description="Account ids. Without: every account the caller may read"),
]

router = APIRouter(tags=["mailbox"])


@router.get("/messages")
async def list_all_messages(
    caller: Caller,
    mailbox: Mailbox,
    search: Search,
    accounts: AccountIds = None,
    folder: Annotated[
        FolderRole | None,
        Query(
            description="A folder role, e.g. all. Left out: the inbox. An account "
            "without such a folder is named in incomplete"
        ),
    ] = None,
    limit: Limit = 50,
    cursor: Annotated[
        str | None,
        Query(
            description="`next_cursor` of the page before. It belongs to its user "
            "and is kept for a day after its last use, at most 50 of a user"
        ),
    ] = None,
) -> MessagePage:
    """Messages of every account the caller may read, merged by the time
    received, newest first. A page may hold fewer messages than `limit`,
    or none, with a `next_cursor` to read on: the list ends where
    `next_cursor` is null. The service keeps the place of a cursor in
    memory. One dropped, or from before the service started last, answers
    `400` with "invalid cursor", and the list starts again without it. An
    account that failed is named in `incomplete`."""
    return await mailbox.list_all_messages(
        caller,
        account_ids=accounts,
        folder_role=folder,
        search=search,
        limit=limit,
        cursor=cursor,
    )


@router.get("/changes", responses=CHANGES_ERRORS)
async def list_all_changes(
    caller: Caller,
    mailbox: Mailbox,
    accounts: AccountIds = None,
    since: Since = None,
    limit: Limit = 100,
) -> ChangePage:
    """Messages created, updated or deleted since `since` in every account
    the caller may read, oldest first, ids only. The state is the same
    point as in the feed of one account."""
    return await mailbox.list_all_changes(
        caller, account_ids=accounts, since=since, limit=limit
    )


@router.get("/sends")
async def list_all_sends(
    caller: Caller,
    mailbox: Mailbox,
    matching: SendSearch,
    accounts: Annotated[
        list[str] | None,
        Query(description="Account ids. Without: every account the caller may audit"),
    ] = None,
    limit: Limit = 50,
    cursor: str | None = None,
) -> Page[SendRecord]:
    """The audit of sends of every account the caller may audit, or of
    those named in `accounts`, newest first. An account deleted since
    stays in it for a caller whose grant names every account. The filter
    parameters narrow the list together."""
    return mailbox.outgoing.list_all_sends(
        caller, account_ids=accounts, limit=limit, cursor=cursor, matching=matching
    )
