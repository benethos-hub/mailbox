"""What a browser painted: the pixels of a screenshot, read from its PNG
without an image library."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

from playwright.sync_api import Page

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Bytes per pixel by the colour type of the PNG: RGB and RGBA, 8 bits.
_CHANNELS = {2: 3, 6: 4}


@dataclass(frozen=True)
class Shot:
    """The pixels of a screenshot, row by row, as (red, green, blue)."""

    width: int
    height: int
    rows: list[list[tuple[int, int, int]]]

    def darkest(self) -> int:
        """The lowest red, green or blue value of the shot: 255 is white."""
        return min(min(pixel) for row in self.rows for pixel in row)

    def darker_than(self, other: Shot) -> int:
        """How much darker the shot is than ``other`` of the same box, at
        the pixel where it differs most: what was painted over it."""
        return max(
            max(was - now for now, was in zip(mine, theirs, strict=True))
            for row, others in zip(self.rows, other.rows, strict=True)
            for mine, theirs in zip(row, others, strict=True)
        )


def _paeth(left: int, up: int, corner: int) -> int:
    guess = left + up - corner
    near = [abs(guess - left), abs(guess - up), abs(guess - corner)]
    return (left, up, corner)[near.index(min(near))]


def decode(png: bytes) -> Shot:
    """The pixels of an 8-bit RGB or RGBA PNG without interlace, as a
    browser's screenshot is."""
    assert png.startswith(_SIGNATURE)
    at, data = len(_SIGNATURE), b""
    width = height = step = 0
    while at < len(png):
        (length,) = struct.unpack(">I", png[at : at + 4])
        kind, body = png[at + 4 : at + 8], png[at + 8 : at + 8 + length]
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            assert depth == 8 and colour in _CHANNELS and body[12] == 0
            step = _CHANNELS[colour]
        elif kind == b"IDAT":
            data += body
        at += 12 + length
    raw = zlib.decompress(data)
    stride = width * step
    before = bytearray(stride)
    rows = []
    for y in range(height):
        start = y * (stride + 1)
        kind, line = raw[start], bytearray(raw[start + 1 : start + 1 + stride])
        for i in range(stride):
            left = line[i - step] if i >= step else 0
            corner = before[i - step] if i >= step else 0
            if kind == 1:
                line[i] = (line[i] + left) & 255
            elif kind == 2:
                line[i] = (line[i] + before[i]) & 255
            elif kind == 3:
                line[i] = (line[i] + (left + before[i]) // 2) & 255
            elif kind == 4:
                line[i] = (line[i] + _paeth(left, before[i], corner)) & 255
        rows.append(
            [tuple(line[x * step : x * step + 3]) for x in range(width)]  # type: ignore[misc]
        )
        before = line
    return Shot(width, height, rows)


def painted(page: Page, x: float, y: float, width: float, height: float) -> Shot:
    """The pixels the page shows in that box of the viewport."""
    clip = {"x": x, "y": y, "width": width, "height": height}
    return decode(page.screenshot(clip=clip))
