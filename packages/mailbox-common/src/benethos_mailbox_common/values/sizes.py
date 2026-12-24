"""Sizes in bytes, and how a message names them."""

from __future__ import annotations

MIB = 1024 * 1024


def megabytes(size: int) -> str:
    """``size`` bytes in whole MiB, for a message: ``25 MiB``."""
    return f"{size // MIB} MiB"


def named(size: int) -> str:
    """``size`` bytes as a message names a bound: whole KiB below one MiB,
    whole MiB from there, so a small bound is never ``0 MiB``."""
    if size < MIB:
        return f"{size // 1024} KiB"
    return megabytes(size)
