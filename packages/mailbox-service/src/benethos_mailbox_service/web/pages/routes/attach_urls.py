"""A user's own addresses the MCP server may fetch a file to attach from,
on a page of their own for the holder of ``set_own_attach_urls``
(docs/mailbox-service/ui/pages.md 3). Only the caller's own list: the
page names no user. A change asks the password once more, and a code or
a passkey with a second factor."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response

from ...services import AttachUrls
from ..deps import Actor, Viewer
from ..forms import failing
from ..passkeys import Confirmed, offered
from ..templates import back, render

router = APIRouter()

ATTACH_URLS_PAGE = "/ui/attach-urls"
# The dialog that changes the list.
CHANGE = "change-urls"


def typed_addresses(text: str) -> list[str]:
    """The addresses typed, one a line, the empty lines left out."""
    return [line.strip() for line in text.splitlines() if line.strip()]


@router.get("/attach-urls")
async def attach_urls_page(
    request: Request, caller: Viewer, attach_urls: AttachUrls
) -> HTMLResponse:
    urls = attach_urls.own(caller)
    return render(
        request,
        "pages/attach_urls.html",
        page="attach_urls",
        urls=urls,
        shared=attach_urls.installation(),
        needs_code=attach_urls.needs_code(caller),
        ways=offered(request, caller.user_id),
    )


@router.post("/attach-urls")
async def set_attach_urls(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    addresses: AttachUrls,
    attach_urls: Annotated[str, Form()] = "",
) -> Response:
    # Without the right the post is refused as the page is, not sent back.
    caller.require("set_own_attach_urls")
    with failing(ATTACH_URLS_PAGE, dialog=CHANGE, first=confirmed.first):
        kept = await addresses.set_own(
            caller,
            typed_addresses(attach_urls),
            confirmed.password,
            confirmed.code,
            confirmed.proof,
        )
    count = len(kept.attach_urls)
    said = "No address is kept." if not count else f"{count} kept."
    return back(request, ATTACH_URLS_PAGE, f"Saved. {said}")
