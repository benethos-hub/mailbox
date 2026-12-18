"""Dependencies shared by the routers: who is calling, the services (from
``web.services``) and the search parameters.

The web layer only establishes the caller. What the caller may do is decided
in the domain.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime

from ...data.models import (
    SEARCH_TEXT_PATTERN,
    MessageFilter,
    SendFilter,
    SendOutcome,
)
from ...domain.auth import is_api_token
from ...domain.paging import LARGEST
from ...domain.rights import Access
from ..limits import signed_in
from ..services import (
    Accounts,
    Auth,
    Connections,
    Discoverer,
    Factors,
    Links,
    Mailbox,
    PasskeyDevices,
    Passwords,
    Roles,
    Tokens,
    TotpDevices,
    Users,
    Webhooks,
)
from ..urls import client_address

__all__ = [
    "Accounts",
    "Caller",
    "Connections",
    "Discoverer",
    "Factors",
    "IdempotencyKey",
    "Limit",
    "Links",
    "Mailbox",
    "Passwords",
    "Roles",
    "Search",
    "SendSearch",
    "Since",
    "Tokens",
    "PasskeyDevices",
    "TotpDevices",
    "Users",
    "Webhooks",
    "authenticate",
]

# How many items a list answers with at most. The default is 50.
Limit = Annotated[int, Query(ge=1, le=LARGEST)]

# The start and the end of a span of time a list is narrowed to.
After = Annotated[
    AwareDatetime | None,
    Query(
        description="At or after this time: ISO 8601 with a zone, "
        "e.g. 2026-09-01T00:00:00+02:00"
    ),
]
Before = Annotated[
    AwareDatetime | None,
    Query(description="Before this time: ISO 8601 with a zone"),
]

# A point in the change feed, from the ``state`` of an earlier answer.
Since = Annotated[
    str | None,
    Query(
        description=(
            "The `state` of an earlier answer. Without it the answer holds "
            "no changes, only the current state to start from."
        )
    ),
]

# A send that is retried, sent once: sending a message and sending a draft.
IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=200,
        description=(
            "Sent again with the same key within 24 hours, the request "
            "returns the first result instead of sending twice. A direct "
            "send whose outcome could not be told answers so again and "
            "sends nothing, one that failed or was denied runs anew. The "
            "same key with a different message answers `409`, unless the "
            "send under it failed or was denied. Without a key a retried "
            "request sends again."
        ),
    ),
]

_bearer = HTTPBearer(auto_error=False, scheme_name="bearerAuth")


async def authenticate(
    request: Request,
    auth: Auth,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Access:
    # On the event loop, not in a worker thread: two requests never check
    # a token and count a failed attempt at the same time.
    # Any other Authorization, another scheme or an empty bearer, is a
    # wrong token: it counts a failure of the address as well.
    # A bearer that is no API token may be the token of a connection,
    # when the service takes connections (CONCEPT 7.9). Its requests
    # count per user and app.
    source = client_address(request)
    if (
        credentials is not None
        and auth.connections is not None
        and not is_api_token(credentials.credentials)
    ):
        access = await auth.authenticate_connection(
            credentials.credentials, source=source
        )
        signed_in(request, f"connect:{access.user_id}:{access.connection}", access)
        return access
    presented = (
        credentials.credentials
        if credentials
        else request.headers.get("authorization") or None
    )
    access = auth.authenticate(presented, source=source)
    signed_in(request, f"token:{access.credential_id}", access)
    return access


Caller = Annotated[Access, Depends(authenticate)]


# --- search parameters, shared by the lists ----------------------------------------


def message_filter(
    q: Annotated[
        str | None,
        Query(
            pattern=SEARCH_TEXT_PATTERN,
            description="Text anywhere: headers and body",
        ),
    ] = None,
    sender: Annotated[
        str | None,
        Query(
            alias="from",
            pattern=SEARCH_TEXT_PATTERN,
            description="Part of the sender's address or name",
        ),
    ] = None,
    to: Annotated[
        str | None,
        Query(pattern=SEARCH_TEXT_PATTERN, description="Part of a To address"),
    ] = None,
    subject: Annotated[
        str | None,
        Query(pattern=SEARCH_TEXT_PATTERN, description="Part of the subject"),
    ] = None,
    after: Annotated[
        date | None,
        Query(
            description="Received from this day on, including it: a day, "
            "YYYY-MM-DD, not a time. Mail is searched by day"
        ),
    ] = None,
    before: Annotated[
        date | None,
        Query(
            description="Received up to this day, not including it: a day, YYYY-MM-DD"
        ),
    ] = None,
    unread: bool | None = None,
    starred: bool | None = None,
    has_attachments: Annotated[
        bool | None,
        Query(
            description="The provider's own search for files, near to the "
            "field has_attachments but not always the same"
        ),
    ] = None,
) -> MessageFilter:
    return MessageFilter(
        text=q,
        sender=sender,
        to=to,
        subject=subject,
        after=after,
        before=before,
        unread=unread,
        starred=starred,
        has_attachments=has_attachments,
    )


Search = Annotated[MessageFilter, Depends(message_filter)]


def send_filter(
    user: Annotated[
        str | None, Query(description="A user id: the sends of that user")
    ] = None,
    outcome: SendOutcome | None = None,
    recipient: Annotated[
        str | None,
        Query(description="Part of a recipient's address, regardless of case"),
    ] = None,
    after: After = None,
    before: Before = None,
) -> SendFilter | None:
    """None when nothing narrows the list."""
    wanted = {
        "user_id": user,
        "outcome": outcome,
        "recipient": recipient,
        "after": after,
        "before": before,
    }
    if all(value is None for value in wanted.values()):
        return None
    return SendFilter.model_validate(wanted)


SendSearch = Annotated[SendFilter | None, Depends(send_filter)]
