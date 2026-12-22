"""Who may sign in with a Microsoft app, as its setting names it and as
the address of the sign-in holds it."""

from __future__ import annotations

import re

# The audiences of Microsoft. An id or a domain names one organisation.
AUDIENCES = ("common", "consumers", "organizations")
_TENANT = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,254}")


def microsoft_tenant(value: str) -> bool:
    """Whether ``value`` names who may sign in: an audience, or the id or
    the domain of one tenant."""
    return value in AUDIENCES or _TENANT.fullmatch(value) is not None
