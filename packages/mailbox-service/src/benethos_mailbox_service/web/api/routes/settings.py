"""The settings that apply."""

from __future__ import annotations

from fastapi import APIRouter

from ...services import SettingsShown
from ..deps import Caller
from ..schemas import ServiceSettings

router = APIRouter(tags=["settings"])


@router.get("/settings")
async def get_settings(caller: Caller, settings: SettingsShown) -> ServiceSettings:
    """The settings the service reads while it runs, in groups, each with
    the value that applies and where it comes from: `default`, `outside`
    when the environment or the settings file names it, or `changed`
    while the service runs. `source` says where the changeable settings
    come from. A secret says whether it is set, never its value or the
    path of its file. The group `installation` shows two settings read at
    the start. The others read at the start alone, such as the storage
    and the master key, are not listed. Settings change on the page
    Settings of the UI and on the command line of the host. Needs the
    right `get_settings` of the service. A caller that came through a
    connected app is refused."""
    return ServiceSettings.of(settings.shown(caller))
