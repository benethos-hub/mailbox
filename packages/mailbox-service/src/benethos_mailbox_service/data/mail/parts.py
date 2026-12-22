"""The parts of a mail: walked, opened to a depth, and their content in
bytes, whatever a stranger nested in what."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from email import message_from_bytes
from email.errors import MessageError
from email.generator import BytesGenerator
from email.message import Message as MimePart
from io import BytesIO
from secrets import token_bytes
from typing import Any

from .decode import writable

# How many mails may be nested in one another and still be opened, decided
# 2026-12-22. A mail attached to a mail holds everything below it, so each
# level costs the whole of what it holds once more. The mail below the
# last one is listed as an attachment, what it holds is not.
MAX_NESTED = 20

# How many containers may lie in one another in one mail that is written:
# each level is copied into the one around it. A mail of a real program
# has a handful.
MAX_CONTAINERS = 20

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


def payload(part: MimePart) -> bytes | None:
    """The content of a part, decoded, that of a mail inside as its
    source. None where the library cannot write it."""
    if not part.is_multipart():
        return content(part)
    inside = _inside(part)
    source = b"" if inside is None else _written(inside)
    if source is None or not _in_base64(part):
        return source
    try:
        return base64.b64decode(source)
    except ValueError:
        return source


def _inside(part: MimePart) -> MimePart | None:
    """The mail a part of the type ``message`` holds."""
    held = part.get_payload()
    inside = held[0] if isinstance(held, list) and held else None
    return inside if isinstance(inside, MimePart) else None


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
    """The size of each part's content. A mail inside is written once,
    without the mails inside it, whose sizes are added: asked one by one,
    each would write all that is below it again."""

    def __init__(self) -> None:
        self._sizes: dict[int, int | None] = {}

    def of(self, part: MimePart) -> int:
        """0 for a part the library cannot write."""
        if part.is_multipart() and not _in_base64(part):
            inside = _inside(part)
            return (self._mail(inside) or 0) if inside is not None else 0
        return len(payload(part) or b"")

    def _mail(self, mail: MimePart) -> int | None:
        found: list[tuple[MimePart, list[bytes] | None, list[MimePart]]] = []
        waiting = [mail]
        while waiting:
            each = waiting.pop()
            if id(each) not in self._sizes:
                own = _own(each)
                texts, mails = own if own is not None else (None, [])
                found.append((each, texts, mails))
                waiting += mails
        # What a mail holds was found after it.
        for each, texts, mails in reversed(found):
            sizes = [self._sizes[id(held)] for held in mails]
            self._sizes[id(each)] = (
                None
                if texts is None or None in sizes
                else sum(map(len, texts)) + sum(size or 0 for size in sizes)
            )
        return self._sizes[id(mail)]


def _written(mail: MimePart) -> bytes | None:
    """The source of ``mail``, each mail inside it written on its own and
    put in its place: written as a whole, each level is copied with all
    that is below it. None where one of them cannot be written."""
    found: list[bytes] = []
    waiting: list[bytes | MimePart] = [mail]
    while waiting:
        each = waiting.pop()
        if isinstance(each, bytes):
            found.append(each)
            continue
        own = _own(each)
        if own is None:
            return None
        texts, mails = own
        for text, held in zip(reversed(texts), [None, *reversed(mails)], strict=True):
            if held is not None:
                waiting.append(held)
            waiting.append(text)
    return b"".join(found)


def _own(mail: MimePart) -> tuple[list[bytes], list[MimePart]] | None:
    """What ``mail`` writes itself, in the pieces between the mails inside
    it, and those mails. None where the library cannot write it, and where
    its containers lie deeper than ``MAX_CONTAINERS``."""
    if _containers(mail) > MAX_CONTAINERS:
        return None
    place = b"\n" + token_bytes(16).hex().encode() + b"\n"
    mails: list[MimePart] = []

    class Apart(BytesGenerator):
        def _handle_message(self, msg: Any) -> None:
            inside = _inside(msg)
            if inside is None:
                super()._handle_message(msg)  # type: ignore[misc]
                return
            mails.append(inside)
            self._fp.write(place)  # type: ignore[attr-defined]

    out = BytesIO()
    try:
        Apart(out, mangle_from_=False).flatten(mail)
    except UNREADABLE:
        return None
    return out.getvalue().split(place), mails


def _containers(mail: MimePart) -> int:
    """How deep the containers of ``mail`` lie in one another, without
    those of the mails inside it."""
    deepest, waiting = 0, [(mail, 1)]
    while waiting:
        part, depth = waiting.pop()
        held = part.get_payload() if part.is_multipart() else None
        if isinstance(held, list) and part.get_content_maintype() == "multipart":
            deepest = max(deepest, depth)
            waiting += [(p, depth + 1) for p in held if isinstance(p, MimePart)]
    return deepest
