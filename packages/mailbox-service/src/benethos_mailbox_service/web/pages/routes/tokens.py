"""A user's tokens: a new one, shown once, and revoking one or several.
A connected app's connection ended. Both are listed on the Access tab
of the user's page."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response

from benethos_mailbox_common.values import text

from ....common.clock import utc_now
from ...services import Connections, Tokens, Users
from ..deps import Actor
from ..forms import FormError, failing, whole_number
from ..navigation import access_tab
from ..session import show_once
from ..templates import back
from ..user_page import TokenForm, user_page

router = APIRouter()


@router.post("/users/{user_id}/tokens")
async def create_token(
    request: Request, caller: Actor, user_id: str, users: Users, tokens: Tokens
) -> Response:
    form = await request.form()
    here = access_tab(user_id)
    typed = TokenForm.of(form)
    name, days = typed.name, typed.days
    with failing(
        here,
        again=lambda err: user_page(
            request, caller, user_id, users, token_form=form, err=err
        ),
    ):
        number = whole_number(days) if days else None
        if days and number is None:
            raise FormError("Days valid must be a whole number.", "expires_at")
        expires_at = _after(number) if number is not None else None
        plain = tokens.create_token(caller, user_id, name, expires_at).plain
    # Shown on the next page, once, and never in the URL.
    show_once(request, f"token:{user_id}", plain)
    return back(request, here)


def _after(days: int) -> datetime:
    """``days`` from now. More than a date holds is the last date, which
    the domain refuses as it does any too far ahead."""
    try:
        return utc_now() + timedelta(days=days)
    except OverflowError:
        return datetime.max.replace(tzinfo=UTC)


@router.post("/users/{user_id}/tokens/{token_id}/revoke")
async def revoke_token(
    request: Request, caller: Actor, user_id: str, token_id: str, tokens: Tokens
) -> Response:
    here = access_tab(user_id)
    with failing(here):
        token = tokens.revoke_token(caller, user_id, token_id)
    return back(request, here, f"Token {token.name} revoked.")


@router.post("/users/{user_id}/tokens/revoke")
async def revoke_tokens(
    request: Request,
    caller: Actor,
    user_id: str,
    tokens: Tokens,
    token: Annotated[list[str] | None, Form()] = None,
) -> Response:
    """The tokens ticked in the list, at once."""
    here = access_tab(user_id)
    with failing(here):
        revoked = tokens.revoke_tokens(caller, user_id, token or [])
    return back(request, here, f"{text.plural(len(revoked), 'token')} revoked.")


@router.post("/users/{user_id}/connections/{app_id}/end")
async def end_connection(
    request: Request,
    caller: Actor,
    user_id: str,
    app_id: str,
    connections: Connections,
) -> Response:
    """The app is locked out at once, what it left in the outbox
    cancelled."""
    here = access_tab(user_id)
    with failing(here):
        name = await connections.end_connection(caller, user_id, app_id)
    return back(request, here, f"Connection to {name} ended.")
