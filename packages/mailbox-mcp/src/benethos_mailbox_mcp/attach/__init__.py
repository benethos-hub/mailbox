"""A new file to attach by its source: read from the folders the
settings name, or fetched below an address they name."""

from __future__ import annotations

from .refusals import MAX_BYTES, refused
from .sources import Allowed, allowing, read, started

__all__ = [
    "Allowed",
    "MAX_BYTES",
    "allowing",
    "read",
    "refused",
    "started",
]
