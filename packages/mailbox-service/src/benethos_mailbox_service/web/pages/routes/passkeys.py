"""Passkeys on the page Second factor: one made by the browser, renamed
and removed, and one of another user's removed from its page
(docs/mailbox-service/AUTHENTICATION.md 5)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response

from ....common.clock import utc_now
from ....domain.auth import MAX_DEVICE_NAME, SETUP, Answer
from ...services import PasskeyDevices
from ..deps import Actor
from ..forms import failing
from ..navigation import access_tab
from ..passkeys import Confirmed, passkey_party, passkeys_work
from ..session import PendingPasskey, pending_passkey, session_of
from ..templates import PASSKEYS_ELSEWHERE, back
from .factor import FACTOR_PAGE, SETUP_RAN_OUT, device_added, devices_removed

router = APIRouter()

ELSEWHERE = PASSKEYS_ELSEWHERE


@router.post("/second-factor/passkeys/begin")
async def begin(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    passkeys: PasskeyDevices,
    name: Annotated[str, Form()] = "",
) -> Response:
    party = passkey_party(request)
    if not passkeys_work(party):
        return back(request, FACTOR_PAGE, error=ELSEWHERE)
    kept = {"name": name[:MAX_DEVICE_NAME]}
    with failing(FACTOR_PAGE, dialog="add-passkey", first=confirmed.first, typed=kept):
        begun = await passkeys.begin(
            caller, name, confirmed.password, party, confirmed.code, confirmed.answer
        )
    session_of(request).passkey = PendingPasskey(
        begun.name, begun.begun.options, begun.begun.challenge, utc_now() + SETUP
    )
    return back(request, FACTOR_PAGE)


@router.post("/second-factor/passkeys/confirm")
async def confirm(
    request: Request,
    caller: Actor,
    passkeys: PasskeyDevices,
    answer: Annotated[str, Form()] = "",
) -> Response:
    session = session_of(request)
    setup, session.passkey = pending_passkey(session), None
    if setup is None:
        return back(request, FACTOR_PAGE, error=SETUP_RAN_OUT)
    if not answer:
        return back(request, FACTOR_PAGE, error="No passkey was made. Start again.")
    made = Answer(passkey_party(request), setup.challenge, answer)
    with failing(FACTOR_PAGE):
        added = passkeys.confirm(caller, setup.name, made)
    return device_added(request, added, f"Passkey {setup.name} added.")


@router.post("/second-factor/passkeys/cancel")
async def cancel(request: Request, _: Actor) -> Response:
    session_of(request).passkey = None
    return back(request, FACTOR_PAGE)


@router.post("/second-factor/passkeys/rename")
async def rename(
    request: Request,
    caller: Actor,
    passkeys: PasskeyDevices,
    device: Annotated[str, Form()] = "",
    name: Annotated[str, Form()] = "",
) -> Response:
    with failing(FACTOR_PAGE):
        passkeys.rename(caller, device, name)
    return back(request, FACTOR_PAGE, "Passkey renamed.")


@router.post("/second-factor/passkeys/remove")
async def remove_own(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    passkeys: PasskeyDevices,
    device: Annotated[list[str] | None, Form()] = None,
) -> Response:
    """One passkey, or those ticked in the list, after one password and one
    code or passkey."""
    dialog = f"remove-{device[0]}" if device and len(device) == 1 else None
    with failing(FACTOR_PAGE, dialog=dialog, first=confirmed.first):
        stamp = await passkeys.remove_own(
            caller, device or [], confirmed.password, confirmed.code, confirmed.answer
        )
    return devices_removed(request, stamp, "Passkey removed.")


@router.post("/users/{user_id}/second-factor/passkeys/{passkey_id}/remove")
async def remove_passkey(
    request: Request,
    user_id: str,
    passkey_id: str,
    caller: Actor,
    passkeys: PasskeyDevices,
) -> Response:
    page = access_tab(user_id)
    with failing(page):
        passkeys.remove_passkey(caller, user_id, passkey_id)
    return back(request, page, "Passkey removed. The user's sessions end.")
