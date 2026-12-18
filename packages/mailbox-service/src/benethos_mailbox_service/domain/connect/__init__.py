"""Connected apps (CONCEPT 7.9): which app may start, what its token is
for (``rules.py``), the sign-in and the consent of an app
(``ConnectService``)."""

from __future__ import annotations

from .rules import (
    MAX_APP_NAME,
    NO_ADDRESS,
    OTHER_HOST,
    allowed_address,
    app_hosts,
    app_name,
    app_refusal,
    audience_for,
)
from .service import Ask, ConnectService, Leave, Missing, Refused

__all__ = [
    "Ask",
    "ConnectService",
    "Leave",
    "Missing",
    "Refused",
    "MAX_APP_NAME",
    "NO_ADDRESS",
    "OTHER_HOST",
    "allowed_address",
    "app_hosts",
    "app_name",
    "app_refusal",
    "audience_for",
]
