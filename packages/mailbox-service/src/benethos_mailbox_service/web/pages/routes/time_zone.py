"""The time zone a person chooses for the times of the UI, on a page of
their own (docs/mailbox-service/ui/workflows.md 6.3)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response

from ...services import Zones
from ..deps import Actor, Viewer
from ..forms import failing
from ..templates import back, render
from ..zone import browser_zone

router = APIRouter()

TIME_ZONE_PAGE = "/ui/time-zone"


@router.get("/time-zone")
async def time_zone_page(
    request: Request, caller: Viewer, zones: Zones
) -> HTMLResponse:
    browser = browser_zone(request)
    return render(
        request,
        "pages/time_zone.html",
        page="time_zone",
        chosen=zones.zone_of(caller) or "",
        browser=str(browser) if browser is not None else None,
        names=zones.names(),
    )


@router.post("/time-zone")
async def choose_time_zone(
    request: Request,
    caller: Actor,
    zones: Zones,
    zone: Annotated[str, Form()] = "",
) -> Response:
    with failing(TIME_ZONE_PAGE):
        chosen = zones.set_zone(caller, zone)
    holds = chosen or str(browser_zone(request) or "UTC")
    return back(request, TIME_ZONE_PAGE, f"Times are now in {holds}.")
