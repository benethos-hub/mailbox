"""The time zone a person chooses for the times of the UI, on the tab
Settings of their own page (docs/mailbox-service/ui/pages.md 3). The
page of its own it had leads there."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response

from ...services import Zones
from ..deps import Actor, Viewer
from ..forms import failing
from ..navigation import settings_tab
from ..templates import back, redirect_to
from ..zone import browser_zone

router = APIRouter()


@router.get("/time-zone")
async def time_zone_page(request: Request, caller: Viewer) -> Response:
    return redirect_to(request, settings_tab(caller.user_id))


@router.post("/time-zone")
async def choose_time_zone(
    request: Request,
    caller: Actor,
    zones: Zones,
    zone: Annotated[str, Form()] = "",
) -> Response:
    here = settings_tab(caller.user_id)
    with failing(here, field="zone"):
        chosen = zones.set_zone(caller, zone.strip())
    holds = chosen or str(browser_zone(request) or "UTC")
    return back(request, here, f"Times are now in {holds}.")
