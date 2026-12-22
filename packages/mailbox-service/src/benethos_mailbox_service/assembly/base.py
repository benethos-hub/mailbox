"""What every service of the domain is built on, handed from
``build_services`` to the parts that build them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ..config import Settings
from ..data.storage import Repositories
from ..domain.activity import ActivityLog
from ..domain.settings import LiveSettings


@dataclass(frozen=True)
class Base:
    """What every service is built on."""

    settings: Settings
    repositories: Repositories
    activity: ActivityLog
    clock: Callable[[], datetime]
    live: LiveSettings
