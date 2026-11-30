"""A download names the charset of a text only where its part named one
Python decodes text with, never a UTF-8 the bytes need not be."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.web.responses import download


def test_a_text_names_the_charset_of_its_part() -> None:
    sent = download(b"Gr\xfc\xdfe", "note.txt", "text/plain", "iso-8859-1")
    assert sent.headers["content-type"] == "text/plain; charset=iso-8859-1"


@pytest.mark.parametrize("charset", [None, "base64", "no-such-charset", "x; y=z"])
def test_a_text_without_a_known_charset_names_none(charset: str | None) -> None:
    sent = download(b"data", "note.txt", "text/plain", charset)
    assert sent.headers["content-type"] == "text/plain"
