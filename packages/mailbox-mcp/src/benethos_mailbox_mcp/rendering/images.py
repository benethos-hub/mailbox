"""The size of an image, read from its header: whether bytes a sender
called an image are one a model takes. Only the header is read, with
the standard library, never the picture."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from benethos_mailbox_common.values import sizes

__all__ = [
    "IMAGE_TYPES",
    "MAX_IMAGE_BYTES",
    "MAX_IMAGE_SIDE",
    "dimensions",
    "taken",
]

# Image types Claude takes as images.
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
# An image goes to the model in one piece, base64 in the result. Larger
# ones go by name only.
MAX_IMAGE_BYTES = 5 * sizes.MIB
# The longest side, in pixels, of an image handed to a model. A larger
# one is refused by the model's API, and a client that keeps the result
# in the conversation then fails on every turn.
MAX_IMAGE_SIDE = 8000

_PNG = b"\x89PNG\r\n\x1a\n"
# The JPEG markers that start a frame and name its size: SOF0 to SOF15
# but DHT (C4), JPG (C8) and DAC (CC).
_FRAMES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


@dataclass(frozen=True, slots=True)
class Size:
    """The width and the height of an image, in pixels."""

    width: int
    height: int


def dimensions(data: bytes, kind: str) -> Size | None:
    """Width and height of ``data`` as an image of media type ``kind``,
    None when its header does not read as one."""
    reader = _READERS.get(kind)
    if reader is None:
        return None
    try:
        found = reader(data)
    except struct.error:
        return None
    if found is None or min(found) < 1:
        return None
    return Size(*found)


def taken(data: bytes, kind: str) -> bool:
    """Whether a model takes ``data`` as an image of media type ``kind``:
    a type it knows, within the bytes and the side handed over, and a
    header that reads as that type."""
    if kind not in IMAGE_TYPES or len(data) > MAX_IMAGE_BYTES:
        return False
    seen = dimensions(data, kind)
    return seen is not None and max(seen.width, seen.height) <= MAX_IMAGE_SIDE


def _png(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(_PNG) or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _gif(data: bytes) -> tuple[int, int] | None:
    if data[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    width, height = struct.unpack("<HH", data[6:10])
    return width, height


def _jpeg(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(b"\xff\xd8"):
        return None
    at = 2
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:  # a fill byte before the marker
            at += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:  # no length follows
            at += 2
            continue
        if marker in (0xD9, 0xDA):  # the end, or the picture, before a frame
            return None
        (length,) = struct.unpack(">H", data[at + 2 : at + 4])
        if marker in _FRAMES:
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            return width, height
        at += 2 + length
    return None


def _webp(data: bytes) -> tuple[int, int] | None:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            return None
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if chunk == b"VP8L":
        if data[20:21] != b"\x2f":
            return None
        (bits,) = struct.unpack("<I", data[21:25])
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8X":
        if len(data) < 30:
            return None
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    return None


_READERS = {
    "image/png": _png,
    "image/gif": _gif,
    "image/jpeg": _jpeg,
    "image/webp": _webp,
}
