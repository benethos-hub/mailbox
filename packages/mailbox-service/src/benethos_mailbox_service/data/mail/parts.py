"""The parts of a mail: walked, opened to a depth, and their content in
bytes, whatever a stranger nested in what."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from contextlib import suppress
from email import message_from_bytes
from email.errors import MessageError
from email.generator import BytesGenerator
from email.message import Message as MimePart
from io import BytesIO
from typing import Any

from .decode import writable

# How many mails may be nested in one another and still be opened, decided
# 2026-12-22. A mail attached to a mail holds everything below it, so each
# level costs the whole of what it holds once more. The mail below the
# last one is listed as an attachment, what it holds is not.
MAX_NESTED = 20

# What the standard library raises on a mail it can make no sense of.
UNREADABLE = (MessageError, LookupError, ValueError, RecursionError)


def walked(message: MimePart) -> Iterator[MimePart]:
    """Every part, a container before what it holds, as ``walk`` gives
    them, without opening a mail nested deeper than ``MAX_NESTED``."""
    waiting = [(message, 0)]
    while waiting:
        part, nested = waiting.pop()
        yield part
        held = part.get_payload() if part.is_multipart() else None
        if not isinstance(held, list):
            continue
        if part.get_content_maintype() == "message":
            nested += 1
        if nested <= MAX_NESTED:
            waiting += [(p, nested) for p in reversed(held) if isinstance(p, MimePart)]


def payload(part: MimePart) -> bytes:
    """The content of a part, decoded, that of a mail inside as its
    source. Empty where the library cannot write it."""
    if not part.is_multipart():
        return content(part)
    held = part.get_payload()
    inside = held[0] if isinstance(held, list) and held else None
    if not isinstance(inside, MimePart):
        return b""
    try:
        source = inside.as_bytes()
    except UNREADABLE:
        return b""
    if not _in_base64(part):
        return source
    try:
        return base64.b64decode(source)
    except ValueError:
        return source


def content(part: MimePart) -> bytes:
    """The bytes of a part that holds no other."""
    try:
        found = part.get_payload(decode=True)
    except UNREADABLE:
        # The library decodes the text by its charset first, also where
        # the bytes are asked for: once more without one.
        encoding = str(part.get("content-transfer-encoding", "")).strip()
        head = f"Content-Transfer-Encoding: {writable(encoding)}\n\n".encode()
        body = part.as_bytes().partition(b"\n\n")[2]
        found = message_from_bytes(head + body).get_payload(decode=True)
    return found if isinstance(found, bytes) else b""


def _in_base64(part: MimePart) -> bool:
    encoding = str(part.get("content-transfer-encoding", ""))
    return encoding.strip().lower() == "base64"


class Sizes:
    """The size of each part's content. Those of the mails inside come
    from writing the whole once: asked one by one, each would write all
    that is below it again."""

    def __init__(self, message: MimePart) -> None:
        self._message = message
        self._inside: dict[int, int] | None = None

    def of(self, part: MimePart) -> int:
        if part.is_multipart() and not _in_base64(part):
            if self._inside is None:
                self._inside = _written(self._message)
            size = self._inside.get(id(part))
            if size is not None:
                return size
        return len(payload(part))


def _written(message: MimePart) -> dict[int, int]:
    """The size of what each mail inside ``message`` holds, by the
    identity of its part. Without those the library cannot write, which
    are asked one by one."""
    found: dict[int, int] = {}

    class Counting(BytesGenerator):
        def _handle_message(self, msg: Any) -> None:
            start = self._fp.tell()  # type: ignore[attr-defined]
            super()._handle_message(msg)  # type: ignore[misc]
            found[id(msg)] = self._fp.tell() - start  # type: ignore[attr-defined]

    with suppress(*UNREADABLE):
        Counting(BytesIO(), mangle_from_=False).flatten(message)
    return found
