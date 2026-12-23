"""Text out of the bytes of a mail, whatever they claim to be.

A sender names the charset of each header word, file name and body, and
Python knows codecs that are no charset of a text: some raise, some hand
back half of a surrogate pair, which no answer and no database can be
written with. Every function here answers a string that encodes to UTF-8.
"""

from __future__ import annotations

import re
from email.errors import MessageError
from email.header import Header, decode_header

# A run of encoded words (RFC 2047), in ASCII, between text that is none.
_WORD = r"=\?[!->@-~]+\?[bBqQ]\?[ ->@-~]*\?="
_WORDS = re.compile(rf"{_WORD}(?:\s+{_WORD})*")
# Where a sender broke a long header over two lines (RFC 5322, 2.2.3).
_FOLD = re.compile(r"(?:\r\n|\r|\n)[ \t]")
# Half of a surrogate pair on its own.
_HALF = re.compile(r"[\ud800-\udfff]")
# Those among them that stand for a raw byte of a header (PEP 383).
_RAW_BYTES = range(0xDC80, 0xDD00)


def writable(value: str) -> str:
    """``value`` with nothing in it that cannot be written. Raw bytes of a
    header read as UTF-8 (RFC 6532), what is none as U+FFFD."""
    if not _HALF.search(value):
        return value
    raw = _HALF.sub(_kept_byte, value).encode("utf-8", "surrogateescape")
    return raw.decode("utf-8", "replace")


def _kept_byte(half: re.Match[str]) -> str:
    return half[0] if ord(half[0]) in _RAW_BYTES else "\ufffd"


def decoded(value: bytes | str, charset: str | None) -> str:
    """``value`` in ``charset``, else in UTF-8: where the charset is not
    known, and where what it names decodes no text, as ``idna`` does."""
    if isinstance(value, str):
        return writable(value)
    try:
        return writable(value.decode((charset or "utf-8").lower(), "ignore"))
    except LookupError:
        return value.decode("utf-8", "ignore")
    except ValueError:
        return value.decode("utf-8", "replace")


def unfolded(raw: str) -> str:
    """A header as one line: each fold, a break and the space or tab after
    it, is a space. Before its words are decoded: a break inside an encoded
    word is the sender's own and stays."""
    return _FOLD.sub(" ", raw)


def header_text(raw: str | Header) -> str:
    """The text of a header, unfolded, its encoded words decoded. As it is
    written where one of them cannot be read: a person then sees what came.
    Beside text beyond ASCII that is written raw, the encoded words are
    decoded on their own: the library hands that text back in another form."""
    if isinstance(raw, Header):
        # Text beyond ASCII written raw, whole and with nothing decoded.
        raw = "".join(decoded(word, charset) for word, charset in decode_header(raw))
    raw = unfolded(raw).lstrip(" ")
    if not raw.isascii():
        return _WORDS.sub(lambda words: header_text(words[0]), writable(raw))
    try:
        words = decode_header(raw)
    except (MessageError, ValueError):
        return writable(str(raw))
    return "".join(decoded(word, charset) for word, charset in words)
