"""PDF pages as PNG images. The only module that imports ``pypdfium2``.

Claude reads images but refuses a PDF handed over as an embedded resource,
so a PDF attachment reaches the model as pictures of its pages. The PNG is
written here with ``zlib``, so no imaging library is needed.
"""

from __future__ import annotations

import struct
import threading
import zlib
from dataclasses import dataclass

import pypdfium2 as pdfium

from ..errors import ToolError
from .images import MAX_IMAGE_SIDE

DPI = 150
# Pixels per page at most. A page's MediaBox decides its size, and a
# hostile PDF can declare one of metres, so a page larger than this is
# rendered smaller, never in more pixels.
MAX_PIXELS = 4_000_000
# Pixels of all pages of one call at most: more pages each get fewer.
MAX_TOTAL_PIXELS = 12_000_000

# PDFium is not thread-safe: one document at a time, also after a call
# that gave up waiting for one.
_ONE_AT_A_TIME = threading.Lock()
# How often a call waiting for its turn looks whether it was given up.
_TURN_SECONDS = 0.5


@dataclass(frozen=True, slots=True)
class Pages:
    images: list[bytes]  # PNG, one per rendered page
    first: int  # number of the first rendered page, from 1
    total: int  # pages in the document


def render(
    data: bytes,
    first: int,
    count: int,
    dpi: int = DPI,
    *,
    abandoned: threading.Event | None = None,
) -> Pages:
    """Pages ``first`` to ``first + count - 1`` as PNG, as far as they exist
    and can be read, within MAX_TOTAL_PIXELS together. ``abandoned``: set
    by a caller that gave up waiting. A call still waiting for its turn
    then ends and renders nothing, so a PDF asked for again and again
    queues no work and keeps no thread."""
    given_up = abandoned or threading.Event()
    while not _ONE_AT_A_TIME.acquire(timeout=_TURN_SECONDS):
        if given_up.is_set():
            raise _given_up()
    try:
        if given_up.is_set():
            raise _given_up()
        return _render(data, first, count, dpi)
    finally:
        _ONE_AT_A_TIME.release()


def _given_up() -> ToolError:
    return ToolError("the PDF was given up before its turn")


def _render(data: bytes, first: int, count: int, dpi: int) -> Pages:
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise ToolError(f"the attachment is not a readable PDF: {exc}") from None
    try:
        total = len(document)
        if first > total:
            raise ToolError(f"the PDF has {total} pages, there is no page {first}")
        numbers = range(first, min(first + count, total + 1))
        budget = min(MAX_PIXELS, MAX_TOTAL_PIXELS // len(numbers))
        images: list[bytes] = []
        for number in numbers:
            try:
                images.append(_page(document, number, dpi, budget))
            except pdfium.PdfiumError:
                if images:
                    break  # The pages before it are worth having.
                raise ToolError(f"page {number} of the PDF cannot be read") from None
        return Pages(images, first, total)
    finally:
        document.close()


def _page(document: pdfium.PdfDocument, number: int, dpi: int, budget: int) -> bytes:
    """Page ``number``, from 1, as PNG."""
    page = document[number - 1]
    try:
        bitmap = page.render(scale=_scale(page, dpi, budget), rev_byteorder=True)
        return _png(
            bytes(bitmap.buffer),
            bitmap.width,
            bitmap.height,
            bitmap.stride,
            bitmap.n_channels,
        )
    finally:
        page.close()


def _scale(page: pdfium.PdfPage, dpi: int, budget: int) -> float:
    """``dpi`` as a scale on the page's points, reduced so that the page
    stays within ``budget`` pixels and no side is longer than an image
    may be. PDFium rounds a side up, hence the one less."""
    width, height = page.get_size()
    scale = dpi / 72
    pixels = max(width, 1.0) * max(height, 1.0) * scale * scale
    if pixels > budget:
        scale *= (budget / pixels) ** 0.5
    return min(scale, (MAX_IMAGE_SIDE - 1) / max(width, height, 1.0))


def _png(pixels: bytes, width: int, height: int, stride: int, channels: int) -> bytes:
    """An 8-bit RGB or RGBA PNG of rows ``stride`` bytes apart."""
    colour = {3: 2, 4: 6}[channels]
    row = width * channels
    raw = b"".join(
        b"\x00" + pixels[y * stride : y * stride + row] for y in range(height)
    )

    def chunk(kind: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", width, height, 8, colour, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
