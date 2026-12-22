"""Whole numbers out of a text somebody else wrote."""

from __future__ import annotations


def whole(value: str | None, digits: int = 20) -> int | None:
    """``value`` as a number of at most ``digits`` digits, None for
    anything else. ``str.isdigit`` alone lets characters through that
    ``int`` cannot read, such as a superscript two, and ``int`` refuses a
    text of thousands of digits."""
    if value is None or not 0 < len(value) <= digits:
        return None
    return int(value) if value.isascii() and value.isdigit() else None
