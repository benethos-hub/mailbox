"""Addresses the MCP server may fetch a file to attach from: a user's
own, on the tab Settings of their own page for the holder of
``set_own_attach_urls``, and a user's, on the same tab of that user's
page for whoever may update the user (docs/mailbox-service/ui/pages.md
3). The list is edited in the page. Save shows in a dialog what would
change and asks the password once more, and a code or a passkey with a
second factor, then saves it once. A list as it was asks nothing. The
page of its own the own list had leads to the tab."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ...services import AttachUrls, Users
from ..address_lists import save_list
from ..deps import Actor, Viewer
from ..navigation import settings_tab
from ..passkeys import Confirmed
from ..templates import redirect_to
from .users import user_page

router = APIRouter()


@router.get("/attach-urls")
async def attach_urls_page(request: Request, caller: Viewer) -> Response:
    return redirect_to(request, settings_tab(caller.user_id))


@router.post("/attach-urls")
async def save_attach_urls(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    users: Users,
    attach_urls: AttachUrls,
) -> Response:
    # Without the right the post is refused as the page is, not sent back.
    caller.require("set_own_attach_urls")
    return await save_list(
        request,
        confirmed,
        settings_tab(caller.user_id),
        review=lambda entries: attach_urls.review_own(caller, entries),
        save=lambda entries, proof: attach_urls.set_own(caller, entries, proof),
        page=lambda entries, review, err: user_page(
            request,
            caller,
            caller.user_id,
            users,
            typed_urls=entries,
            url_review=review,
            err=err,
            first=confirmed.first,
        ),
        done="Saved.",
    )


@router.post("/users/{user_id}/attach-urls")
async def save_user_attach_urls(
    request: Request,
    caller: Actor,
    user_id: str,
    confirmed: Confirmed,
    users: Users,
    addresses: AttachUrls,
) -> Response:
    """The user's list, saved once after the caller's own proof. Apart
    from the form of name, roles and rights, which asks none."""
    # Without the right the post is refused as a page is, not sent back.
    caller.require("update_user")
    return await save_list(
        request,
        confirmed,
        settings_tab(user_id),
        review=lambda entries: addresses.review_for(caller, user_id, entries),
        save=lambda entries, proof: addresses.set_for(caller, user_id, entries, proof),
        page=lambda entries, review, err: user_page(
            request,
            caller,
            user_id,
            users,
            typed_urls=entries,
            url_review=review,
            err=err,
            first=confirmed.first,
        ),
        done="Addresses saved.",
    )
