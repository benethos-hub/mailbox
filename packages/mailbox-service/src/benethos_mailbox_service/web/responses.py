"""Responses both front ends build the same way."""

from __future__ import annotations

import re
from urllib.parse import quote

from fastapi.responses import Response

# A charset's name as a header may carry it.
_CHARSET_NAME = re.compile(r"[A-Za-z0-9._:+-]{1,40}")


def download(
    data: bytes, filename: str, media_type: str, charset: str | None = None
) -> Response:
    """Bytes to save as a file, never rendered in the browser. A text
    names ``charset`` where Python knows it as one for text. Without it,
    the type stands alone: the framework would add UTF-8, which the bytes
    need not be."""
    content_type = media_type
    if charset is not None and _text_charset(charset):
        content_type = f"{media_type}; charset={charset}"
    return Response(
        content=data,
        headers={
            "Content-Type": content_type,
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
        },
    )


def _text_charset(name: str) -> bool:
    """Whether ``name`` decodes text. Python knows codecs such as
    ``base64`` too, which turn bytes into bytes."""
    if not _CHARSET_NAME.fullmatch(name):
        return False
    try:
        b"x".decode(name, "replace")
    except (LookupError, UnicodeError):
        return False
    return True
