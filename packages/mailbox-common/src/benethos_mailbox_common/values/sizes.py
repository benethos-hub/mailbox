"""Sizes in bytes, and how a message names them."""

from __future__ import annotations

MIB = 1024 * 1024


def megabytes(size: int) -> str:
    """``size`` bytes in whole MiB, for a message: ``25 MiB``."""
    return f"{size // MIB} MiB"
