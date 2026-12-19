"""The type of a file as a header may carry it: ``type/subtype`` of
RFC 2045 tokens in ASCII. A mail or a provider's API may hand anything
else, and an answer whose header cannot be written fails."""

from __future__ import annotations

import re

OCTET_STREAM = "application/octet-stream"
_TYPE = re.compile(r"[A-Za-z0-9!#$&^_.+-]{1,127}/[A-Za-z0-9!#$&^_.+-]{1,127}")


def media_type(value: str | None) -> str:
    """``value`` where it is such a type, else ``application/octet-stream``."""
    if value and _TYPE.fullmatch(value):
        return value
    return OCTET_STREAM
