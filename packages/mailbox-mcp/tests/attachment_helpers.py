"""What the tests of ``get_attachment`` share: a PDF to serve, the
service that serves an attachment, the call and what came back."""

from __future__ import annotations

import struct
from collections.abc import Callable

import httpx
from mcp.types import ContentBlock, EmbeddedResource, ImageContent, TextContent

from benethos_mailbox_mcp.tools import reading

URL = "/v1/accounts/acc_1/messages/msg_1/attachments/att_0"


def make_pdf(pages: int, width: int = 612, height: int = 792) -> bytes:
    """A small valid PDF with ``pages`` pages of text."""
    kids = b" ".join(b"%d 0 R" % (3 + 2 * i) for i in range(pages))
    font = 3 + 2 * pages
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages),
    ]
    for i in range(pages):
        text = b"BT /F1 24 Tf 72 700 Td (Page %d) Tj ET" % (i + 1)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>"
            % (width, height, 4 + 2 * i, font)
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def png_size(data: bytes) -> tuple[int, int]:
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def serving(
    data: bytes, content_type: str, filename: str = "file"
) -> Callable[[httpx.Request], httpx.Response]:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == URL
        return httpx.Response(
            200,
            content=data,
            headers={
                "content-type": content_type,
                "content-disposition": f"attachment; filename*=UTF-8''{filename}",
            },
        )

    return handle


async def call(**options: int) -> list[ContentBlock]:
    result = await reading.get_attachment("acc_1", "msg_1", "att_0", **options)
    return list(result.content)


def texts(content: list[ContentBlock]) -> list[str]:
    return [part.text for part in content if isinstance(part, TextContent)]


def images(content: list[ContentBlock]) -> list[ImageContent]:
    return [part for part in content if isinstance(part, ImageContent)]


def files(content: list[ContentBlock]) -> list[EmbeddedResource]:
    return [part for part in content if isinstance(part, EmbeddedResource)]
