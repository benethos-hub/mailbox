"""Responses both front ends build the same way, the header every answer
of the service carries, and the answer to a failure nobody expected."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..common.media import media_type as checked_type

_NOSNIFF = (b"x-content-type-options", b"nosniff")

# The answer of a download in the OpenAPI document: the bytes in the
# attachment's own type, any type, always as a file to save.
DOWNLOAD_ANSWER: dict[str, Any] = {
    "content": {"*/*": {"schema": {"type": "string", "format": "binary"}}},
    "description": (
        "The attachment in its own type, always as a download: "
        "`Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`."
    ),
}

# A charset's name as a header may carry it.
_CHARSET_NAME = re.compile(r"[A-Za-z0-9._:+-]{1,40}")


def download(
    data: bytes, filename: str, media_type: str, charset: str | None = None
) -> Response:
    """Bytes to save as a file, never rendered in the browser. A text
    names ``charset`` where Python knows it as one for text. Without it,
    the type stands alone: the framework would add UTF-8, which the bytes
    need not be. A type a header cannot carry is sent as bytes, which
    have no charset."""
    content_type = checked_type(media_type)
    carried = content_type == media_type
    if carried and charset is not None and _text_charset(charset):
        content_type = f"{content_type}; charset={charset}"
    # A slash too: the value of filename* takes none (RFC 5987).
    named = quote(filename, safe="")
    return Response(
        content=data,
        headers={
            "Content-Type": content_type,
            "Content-Disposition": f"attachment; filename*=UTF-8''{named}",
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


class NoSniff:
    """ASGI middleware: every answer tells a browser to take its content
    type as given and not to guess one from the bytes. An answer that
    names it already, as the pages of the UI do, keeps its one copy."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if not any(name.lower() == _NOSNIFF[0] for name, _ in headers):
                    message["headers"] = [*headers, _NOSNIFF]
            await send(message)

        await self.app(scope, receive, send_with_header)


class Unexpected:
    """ASGI middleware: a failure no handler answered gets the answer
    ``answer`` makes of it, while nothing of an answer has been sent. Once
    the start of one is out, it sends nothing more and raises on, as the
    framework's outermost layer does: the web server ends the connection
    and logs the failure. Added before the middleware that sets headers,
    so its answer carries them."""

    def __init__(
        self, app: ASGIApp, answer: Callable[[Request, Exception], Response]
    ) -> None:
        self.app = app
        self.answer = answer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, watched)
        except Exception as exc:
            if started:
                raise
            response = self.answer(Request(scope, receive), exc)
            await response(scope, receive, send)
