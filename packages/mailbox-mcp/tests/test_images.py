"""The size of an image read from its header, for each type a model
takes, and None for bytes that do not read as one."""

from __future__ import annotations

import struct

import pytest

from benethos_mailbox_mcp.rendering import images


def png(width: int, height: int) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x02\x00\x00\x00"
    )


def gif(width: int, height: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00"


def jpeg(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    frame = b"\xff\xc0" + struct.pack(">HBHH", 17, 8, height, width) + b"\x00" * 10
    return b"\xff\xd8" + app0 + frame + b"\xff\xd9"


def webp(chunk: bytes, body: bytes) -> bytes:
    data = chunk + struct.pack("<I", len(body)) + body
    return b"RIFF" + struct.pack("<I", 4 + len(data)) + b"WEBP" + data


def webp_lossy(width: int, height: int) -> bytes:
    return webp(
        b"VP8 ", b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", width, height)
    )


def webp_lossless(width: int, height: int) -> bytes:
    bits = (width - 1) | ((height - 1) << 14)
    return webp(b"VP8L", b"\x2f" + struct.pack("<I", bits))


def webp_extended(width: int, height: int) -> bytes:
    size = (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return webp(b"VP8X", b"\x00\x00\x00\x00" + size)


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (png(640, 480), "image/png"),
        (gif(640, 480), "image/gif"),
        (jpeg(640, 480), "image/jpeg"),
        (webp_lossy(640, 480), "image/webp"),
        (webp_lossless(640, 480), "image/webp"),
        (webp_extended(640, 480), "image/webp"),
    ],
)
def test_the_header_names_the_size(data: bytes, kind: str) -> None:
    assert images.dimensions(data, kind) == images.Size(640, 480)


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (b"not an image at all", "image/png"),
        (png(640, 480)[:20], "image/png"),
        (png(0, 480), "image/png"),
        (gif(640, 480), "image/png"),
        (b"\xff\xd8\xff\xd9", "image/jpeg"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8Z", "image/webp"),
        (png(640, 480), "image/svg+xml"),
    ],
)
def test_bytes_that_do_not_read_as_their_type_have_no_size(
    data: bytes, kind: str
) -> None:
    assert images.dimensions(data, kind) is None
