"""The time zone a person chooses for the times of the UI, on the tab
Settings of their own page (docs/mailbox-service/ui/pages.md 3)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response

from ...services import Zones
from ..deps import Actor
from ..forms import failing
from ..navigation import settings_tab
from ..templates import back
from ..zone import browser_zone

router = APIRouter()


@router.post("/time-zone")
async def choose_time_zone(
    request: Request,
    caller: Actor,
    zones: Zones,
    zone: Annotated[str, Form()] = "",
) -> Response:
    here = settings_tab(caller.user_id)
    with failing(here, typed={"zone": zone}):
        chosen = zones.set_zone(caller, zone.strip())
    holds = chosen or str(browser_zone(request) or "UTC")
    return back(request, here, f"Times are now in {holds}.")
