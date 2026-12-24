"""A mail is handed to the parser in pieces: the message is the one the
library reads from the whole, wherever a piece ends, and takes no copy of
the mail several times its size."""

from __future__ import annotations

import random
import tracemalloc
from email import message_from_bytes
from email.message import Message as MimePart
from typing import Any

import pytest

from benethos_mailbox_service.data.mail.parse import PIECE, ParsedMessage, read_mail
from benethos_mailbox_service.data.mail.parts import UNREADABLE

from .mutated_helpers import MIXED, PLAIN, mutated

# Each of them is cut at every byte: inside a CRLF, a boundary's line, a
# header that goes on in the next line and the bytes of a letter.
CUT = {
    "plain": PLAIN,
    "mixed": MIXED,
    "crlf": MIXED.replace(b"\n", b"\r\n"),
    "empty": b"",
    "no body": b"Subject: a",
    "no end": b"Subject: a\r\n\r\nno end",
    "folded": b"Subject: one\r\n two\r\n\tthree\r\nTo: a@example.org\r\n\r\nx\r\n",
    "bare ends": b"Subject: a\r\n\r\none\rtwo\nthree\r\r\nfour\n\r",
    "raw bytes": b"Subject: \xc3\xa4 \xff\r\n\r\n"
    b"\xe4\x00\x85\xe2\x80\xa8\x0b\x0c end\r\n",
    "no last boundary": b"Content-Type: multipart/mixed; boundary=b\n\n--b\n\nx\n--",
}


def _content(part: MimePart) -> object:
    """What the parser kept as the content of a part. Some versions of
    Python cannot hand it out where the charset is a broken one: then the
    kind of the failure, the same for both messages."""
    try:
        return part.get_payload()
    except (*UNREADABLE, TypeError) as exc:
        return type(exc)


def _told(mail: MimePart) -> list[Any]:
    """Everything the parser wrote into a message, part by part."""
    return [
        (
            type(part),
            type(part.policy),
            part.items(),
            None if part.is_multipart() else _content(part),
            part.preamble,
            part.epilogue,
            [type(defect) for defect in part.defects],
        )
        for part in mail.walk()
    ]


@pytest.mark.parametrize("piece", [1, 2, 3, 5, 64, PIECE])
@pytest.mark.parametrize("raw", CUT.values(), ids=CUT.keys())
def test_it_does_not_matter_where_a_piece_ends(raw: bytes, piece: int) -> None:
    whole, pieces = message_from_bytes(raw), read_mail(raw, piece).obj
    assert _told(pieces) == _told(whole)
    assert pieces.as_bytes() == whole.as_bytes()


@pytest.mark.parametrize("seed", range(4))
def test_a_mail_chance_changed_is_the_same_in_pieces(seed: int) -> None:
    chance = random.Random(seed)
    for _ in range(60):
        raw = mutated(chance)
        piece = chance.choice((1, 7, 100))
        assert _told(read_mail(raw, piece).obj) == _told(message_from_bytes(raw)), raw


def test_a_large_mail_is_read_without_a_large_copy() -> None:
    """The text of the whole mail took more than seven times its size."""
    raw = b"Subject: large\r\n\r\n" + (b"A" * 76 + b"\r\n") * 50_000
    tracemalloc.start()
    try:
        ParsedMessage(raw)
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert most < 4 * len(raw)
