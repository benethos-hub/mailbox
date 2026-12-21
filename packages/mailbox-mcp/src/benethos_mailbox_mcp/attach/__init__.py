"""A new file to attach by its source: read from the folders the
settings name, or fetched below an address they name."""

from __future__ import annotations

from .fetch import Fetches
from .refusals import MAX_BYTES, refused
from .sources import (
    Allowed,
    Fetching,
    allowing,
    read,
    started,
    started_per_caller,
)

__all__ = [
    "Allowed",
    "Fetches",
    "Fetching",
    "MAX_BYTES",
    "allowing",
    "read",
    "refused",
    "started",
    "started_per_caller",
]
