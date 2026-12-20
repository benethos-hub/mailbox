"""Rights: who may do what (docs/mailbox-service/PERMISSIONS.md).

The catalogue of rights and groups is ``permissions``, what one caller
may do is ``Access``.
"""

from __future__ import annotations

from . import permissions
from .access import (
    ADMIN_SERVICE,
    CONNECTION,
    Access,
    SendLimit,
    connection_of,
    through_connection,
)
from .permissions import permission_of

__all__ = [
    "ADMIN_SERVICE",
    "CONNECTION",
    "connection_of",
    "through_connection",
    "Access",
    "SendLimit",
    "permission_of",
    "permissions",
]
