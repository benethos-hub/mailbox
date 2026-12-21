"""A new file to attach by its source: read from the folders the
settings name, or fetched below an address they name."""

from __future__ import annotations

from .sources import MAX_BYTES, Allowed, allowing, read, refused, started

__all__ = [
    "Allowed",
    "MAX_BYTES",
    "allowing",
    "read",
    "refused",
    "started",
]
