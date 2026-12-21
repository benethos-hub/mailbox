"""A user's own addresses the MCP server may fetch a file to attach from,
on a page of their own for the holder of ``set_own_attach_urls``
(docs/mailbox-service/ui/pages.md 3). Only the caller's own list: the
page names no user. The list is edited in the page and saved once, after
the password once more, and a code or a passkey with a second factor.
A list as it was asks nothing."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from ....domain.rights import Access
from ....domain.users import AttachUrlService
from ...services import AttachUrls
from ..deps import Actor, Viewer
from ..forms import REFUSED, failing
from ..passkeys import Confirmed, offered
from ..templates import back, render

router = APIRouter()

ATTACH_URLS_PAGE = "/ui/attach-urls"

# The field every entry of the list is sent as.
FIELD = "attach_urls"


async def typed_entries(request: Request) -> list[str]:
    """Each entry of the list as sent, the field of a new one among them."""
    return [str(value) for value in (await request.form()).getlist(FIELD)]


def kept_note(urls: list[str]) -> str:
    """The words after a list is saved."""
    return f"{len(urls)} kept." if urls else "None kept."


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
    err: str | None = None,
) -> HTMLResponse:
    """The page, with what was typed where a save was refused."""
    held = attach_urls.own(caller)
    return render(
        request,
        "pages/attach_urls.html",
        page="attach_urls",
        status_code=REFUSED if err else 200,
        err=err,
        urls=[url for url in typed if url.strip()] if typed is not None else held,
        was=held,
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
    entries = await typed_entries(request)
    # Without the right the post is refused as the page is, not sent back.
    caller.require("set_own_attach_urls")
    with failing(
        ATTACH_URLS_PAGE,
        again=lambda err: _page(request, caller, attach_urls, entries, err),
    ):
        saved = await attach_urls.set_own(caller, entries, confirmed.proven())
    if not saved.changed:
        return back(request, ATTACH_URLS_PAGE, "Nothing changed.")
    return back(request, ATTACH_URLS_PAGE, f"Saved. {kept_note(saved.urls)}")
