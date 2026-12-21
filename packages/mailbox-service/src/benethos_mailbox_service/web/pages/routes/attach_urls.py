"""Addresses the MCP server may fetch a file to attach from: a user's
own, on a page of their own for the holder of ``set_own_attach_urls``,
and a user's, on that user's page for whoever may update the user
(docs/mailbox-service/ui/pages.md 3). The list is edited in the page.
Save shows in a dialog what would change and asks the password once
more, and a code or a passkey with a second factor, then saves it once.
A list as it was asks nothing."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from ....domain.rights import Access
from ....domain.users import AddressReview, AttachUrlService
from ...services import AttachUrls, Users
from ..address_lists import DIALOG, save_list
from ..deps import Actor, Viewer
from ..forms import REFUSED
from ..passkeys import Confirmed, offered
from ..templates import render
from .users import user_page

router = APIRouter()

ATTACH_URLS_PAGE = "/ui/attach-urls"


@router.get("/attach-urls")
async def attach_urls_page(
    request: Request, caller: Viewer, attach_urls: AttachUrls
) -> HTMLResponse:
    return _page(request, caller, attach_urls)


def _page(
    request: Request,
    caller: Access,
    attach_urls: AttachUrlService,
    typed: list[str] | None = None,
    review: AddressReview | None = None,
    err: str | None = None,
    first: str | None = None,
) -> HTMLResponse:
    """The page, with what was typed where a save was refused or waits
    in its dialog."""
    held = attach_urls.own(caller)
    return render(
        request,
        "pages/attach_urls.html",
        page="attach_urls",
        status_code=REFUSED if err else 200,
        err=err,
        urls=[url for url in typed if url.strip()] if typed is not None else held,
        was=held,
        review=review,
        open_dialog=DIALOG if review is not None else None,
        open_first=first,
        shared=attach_urls.installation(),
        needs_code=attach_urls.needs_code(caller),
        ways=offered(request, caller.user_id),
    )


@router.post("/attach-urls")
async def save_attach_urls(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    attach_urls: AttachUrls,
) -> Response:
    # Without the right the post is refused as the page is, not sent back.
    caller.require("set_own_attach_urls")
    return await save_list(
        request,
        confirmed,
        ATTACH_URLS_PAGE,
        review=lambda entries: attach_urls.review_own(caller, entries),
        save=lambda entries, proof: attach_urls.set_own(caller, entries, proof),
        page=lambda entries, review, err: _page(
            request, caller, attach_urls, entries, review, err, confirmed.first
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
        f"/ui/users/{user_id}",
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
