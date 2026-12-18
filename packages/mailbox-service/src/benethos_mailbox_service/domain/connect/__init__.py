"""Connected apps (CONCEPT 7.9): which app may start, what its token is
for (``rules.py``)."""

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

__all__ = [
    "MAX_APP_NAME",
    "NO_ADDRESS",
    "OTHER_HOST",
    "allowed_address",
    "app_hosts",
    "app_name",
    "app_refusal",
    "audience_for",
]
