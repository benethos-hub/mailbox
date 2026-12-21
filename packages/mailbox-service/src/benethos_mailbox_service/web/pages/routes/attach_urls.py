"""A user's own addresses the MCP server may fetch a file to attach from,
on a page of their own for the holder of ``set_own_attach_urls``
(docs/mailbox-service/ui/pages.md 3). Only the caller's own list: the
page names no user."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response

from ...services import AttachUrls
from ..deps import Actor, Viewer
from ..forms import failing
from ..templates import back, render

router = APIRouter()

ATTACH_URLS_PAGE = "/ui/attach-urls"


@router.get("/attach-urls")
async def attach_urls_page(
    request: Request, caller: Viewer, attach_urls: AttachUrls
) -> HTMLResponse:
    return render(
        request,
        "pages/attach_urls.html",
        page="attach_urls",
        urls=attach_urls.own(caller),
        shared=attach_urls.installation(),
    )


@router.post("/attach-urls")
async def set_attach_urls(
    request: Request,
    caller: Actor,
    addresses: AttachUrls,
    attach_urls: Annotated[str, Form()] = "",
) -> Response:
    # Without the right the post is refused as the page is, not sent back.
    caller.require("set_own_attach_urls")
    typed = [line.strip() for line in attach_urls.splitlines() if line.strip()]
    with failing(ATTACH_URLS_PAGE):
        kept = addresses.set_own(caller, typed)
    count = len(kept.attach_urls)
    said = "No address is kept." if not count else f"{count} kept."
    return back(request, ATTACH_URLS_PAGE, f"Saved. {said}")
