"""The overview (docs/mailbox-service/UI.md, section 5): who is signed in, its accounts,
and for those who may list accounts what needs attention."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ....domain.rights import Access
from ....domain.system import Overview
from ....domain.users import AccountRights, TokenService
from ....errors import ForbiddenError
from ...services import Status, Tokens, Users
from ..deps import Viewer
from ..effective import AccountRow, view_of
from ..navigation import mail_url, outboxes
from ..session import is_reload, session_of
from ..templates import render, render_part

router = APIRouter()


@dataclass(frozen=True)
class Row:
    """One of the caller's accounts, with where its links lead."""

    rights: AccountRights
    view: AccountRow
    page: str | None
    mail: str | None


@router.get("")
async def home(
    request: Request, caller: Viewer, users: Users, tokens: Tokens, status: Status
) -> HTMLResponse:
    """The rights per account as the user page shows them: whole groups
    as groups, the rest as single operations. A reload of the card
    Service gets the card alone."""
    overview = status.overview(caller) if caller.sees_status() else None
    card = _service_card(caller, overview)
    if overview is not None:
        card["authorization"] = await status.authorization(caller)
    if is_reload(request):
        return render_part(request, "partials/service_card.html", **card)
    rights = users.me(caller)
    view = view_of(rights)
    rows = [
        Row(
            rights=account,
            view=row,
            page=(
                f"/ui/accounts/{account.id}"
                if caller.allows("get_account", account.id)
                else None
            ),
            mail=(
                mail_url(account.id)
                if caller.allows("list_messages", account.id)
                else None
            ),
        )
        for account, row in zip(rights.accounts, view.accounts, strict=True)
    ]
    return render(
        request,
        "pages/home.html",
        page="home",
        rights=rights,
        view=view,
        rows=rows,
        anywhere=any(row.view.warnings for row in rows),
        # The column Sending, where the caller may send from an account.
        sends=any(row.rights.sending for row in rows),
        previous_sign_in=session_of(request).previous_sign_in,
        # The next steps of a new installation: the first account, a token.
        can_connect=caller.allows("create_account"),
        token_step=_token_step(caller, tokens),
        # The dots of the page, from what the card read.
        dots=overview.attention if overview is not None else None,
        **card,
    )


def _token_step(caller: Access, tokens: TokenService) -> str | None:
    """What the card You says of the caller's own tokens: "make" without
    an active one where it may make one, "ask" where it may not, nothing
    with one or where it may not see them."""
    if not caller.allows("list_tokens"):
        return None
    try:
        own = tokens.list_tokens(caller, caller.user_id)
    except ForbiddenError:
        return None
    if any(tokens.token_state(token) == "active" for token in own):
        return None
    return "make" if caller.allows("create_token") else "ask"


def _service_card(caller: Access, overview: Overview | None) -> dict[str, Any]:
    """What the card Service shows: nothing for whom may not see the
    state, the figures of the whole service for whom may read them."""
    service = overview.status if overview is not None else None
    figures = overview.figures if overview is not None else None
    return {
        "service": service,
        "figures": figures,
        # Whether the authorization server of connected apps answers,
        # None without one.
        "authorization": None,
        # Where the syncing is switched on again, for whom may.
        "can_settings": caller.allows("get_settings"),
        # The accounts of the card whose outbox the caller may open: a
        # count links there, else it is text alone.
        "outboxes": outboxes(
            caller,
            (health.account.id for health in (service.attention if service else ())),
        ),
    }
