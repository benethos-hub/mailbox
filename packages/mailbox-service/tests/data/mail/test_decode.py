"""Whatever a mail claims about itself, what is read from it can be
written: into an answer, and into the database."""

from __future__ import annotations

from email.message import EmailMessage

import pytest

from benethos_mailbox_service.data.mail import convert, parse, parts
from benethos_mailbox_service.data.mail.decode import decoded, header_text, writable
from benethos_mailbox_service.data.mail.parse import ParsedMessage
from benethos_mailbox_service.data.models import Message

# Encoded words that raise, or decode to half of a surrogate pair.
WORDS = [
    "=?utf-8?b?a?=",
    "=?utf-7?q?+2AA-?=",
    "=?utf-7?q?+2D0-?=",
    "=?unicode_escape?q?=5Cud83d?=",
    "=?raw_unicode_escape?q?=5Cud83d?=",
    "=?undefined?q?x?=",
    "=?idna?q?x?=",
    "=?punycode?q?=FF?=",
    "=?rot13?q?x?=",
    "=?no-such-charset?q?=FC?=",
]
# Nothing of these is left where a byte no charset can place is dropped.
LEAVE_NOTHING = {"=?punycode?q?=FF?=", "=?no-such-charset?q?=FC?="}
CHARSETS = ["utf-7", "unicode_escape", "undefined", "idna", "punycode", "nope", "hex"]


def _read(raw: bytes) -> Message:
    """The message as an adapter reads it, written as an answer writes it."""
    parsed = ParsedMessage(raw)
    fields = {**convert.summary_fields(parsed), **convert.message_fields(parsed)}
    message = Message(id="m", account_id="a", folders=[], keywords=[], **fields)
    assert message.model_dump_json()
    return message


@pytest.mark.parametrize("word", WORDS)
def test_a_word_nobody_can_decode_leaves_the_message_readable(word: str) -> None:
    head = (
        f"From: {word} <alice@example.org>\r\n"
        f"To: {word} <me@example.com>, bob@example.org\r\n"
        f"Cc: {word} <carol@example.org>\r\nReply-To: {word} <dave@example.org>\r\n"
        f"Subject: {word}\r\nMIME-Version: 1.0\r\n"
        f'Content-Type: application/pdf; name="{word}"\r\nContent-ID: <{word}>\r\n'
        "\r\nx\r\n"
    )
    found = _read(head.encode())
    assert found.subject or word in LEAVE_NOTHING
    assert found.sender is not None and found.sender.email == "alice@example.org"
    assert [a.email for a in found.to] == ["me@example.com", "bob@example.org"]
    assert [a.email for a in found.cc] == ["carol@example.org"]
    assert [a.email for a in found.reply_to] == ["dave@example.org"]
    [attached] = found.attachments
    assert attached.filename or word in LEAVE_NOTHING


def test_a_word_cut_in_its_middle_is_shown_as_it_came() -> None:
    assert header_text("=?utf-8?b?a?=") == "=?utf-8?b?a?="
    assert header_text("=?utf-8?q?Gr=C3=BC=C3=9Fe?=") == "Grüße"


@pytest.mark.parametrize("charset", CHARSETS)
@pytest.mark.parametrize("subtype", ["plain", "html"])
def test_a_body_in_a_charset_that_is_none_is_read(charset: str, subtype: str) -> None:
    head = f"Subject: x\r\nContent-Type: text/{subtype}; charset={charset}\r\n"
    found = _read(head.encode() + b"\r\nHello +2D0- \xff\r\n")
    body = found.text_body if subtype == "plain" else found.html_body
    assert body
    encoded = head.encode() + b"Content-Transfer-Encoding: base64\r\n\r\nSGVsbG8=\r\n"
    found = _read(encoded)
    body = found.text_body if subtype == "plain" else found.html_body
    assert body


def test_a_file_name_in_a_charset_that_is_none_is_read() -> None:
    raw = (
        b"Subject: x\r\nMIME-Version: 1.0\r\nContent-Type: application/pdf\r\n"
        b"Content-Disposition: attachment; filename*0*=idna''offer%2Epdf\r\n\r\nx\r\n"
    )
    [attached] = _read(raw).attachments
    assert attached.filename and "offer" in attached.filename


def test_raw_bytes_of_a_header_read_alike_for_the_index_and_the_message() -> None:
    """As spam writes them: no list, no index and no answer holds half of
    a surrogate pair."""
    block = (
        b"Message-ID: <\xff@example.org>\r\nIn-Reply-To: <\xfe@example.org>\r\n"
        b"References: <\xff@example.org> <\xc3\xa4@example.org>\r\n\r\n"
    )
    indexed = parse.thread_headers_of(block)
    found = ParsedMessage(b"Subject: x\r\n" + block + b"hi\r\n")
    assert found.thread_headers == indexed
    assert found.message_id == "<\ufffd@example.org>"
    assert found.references == ["<\ufffd@example.org>", "<ä@example.org>"]
    assert _read(b"Subject: x\r\n" + block + b"hi\r\n").in_reply_to


def test_a_mail_inside_in_broken_base64_is_read() -> None:
    raw = (
        b"Subject: x\r\nMIME-Version: 1.0\r\nContent-Type: message/rfc822\r\n"
        b"Content-Transfer-Encoding: base64\r\n\r\na\r\n"
    )
    [attached] = _read(raw).attachments
    assert attached.content_type == "message/rfc822"


def test_what_reads_well_stays_as_it_is() -> None:
    assert writable("Grüße \U0001f600") == "Grüße \U0001f600"
    assert writable("a\udcc3\udca4b\ud83d") == "aäb\ufffd"
    assert decoded(b"Gr\xfc\xdfe", "iso-8859-1") == "Grüße"
    assert decoded("as it is", "idna") == "as it is"


# --- mails in mails --------------------------------------------------------------


def _nested(depth: int, size: int = 100) -> bytes:
    mail = EmailMessage()
    mail["Subject"] = "innermost"
    mail.set_content("x" * 60 + "\n")
    mail.add_attachment(b"y" * size, "application", "pdf", filename="deep.pdf")
    raw = mail.as_bytes()
    for level in range(depth):
        head = f"Subject: level {depth - level}\nMIME-Version: 1.0\n"
        raw = head.encode() + b"Content-Type: message/rfc822\n\n" + raw
    return raw


def test_mails_in_mails_are_opened_to_a_depth_and_named_below_it() -> None:
    within = _read(_nested(parts.MAX_NESTED))
    assert [a.filename for a in within.attachments].count("deep.pdf") == 1
    assert len(within.attachments) == parts.MAX_NESTED + 1
    beyond = _read(_nested(100))
    assert "deep.pdf" not in [a.filename for a in beyond.attachments]
    # The last one listed holds all that was not opened.
    assert len(beyond.attachments) == parts.MAX_NESTED + 1
    assert b"level 100" in ParsedMessage(_nested(100)).attachments[-1].payload


def test_a_mail_inside_costs_its_size_once_at_a_time() -> None:
    """The payloads are read one by one and not kept: a hundred levels of
    a mail once held a hundred times its size."""
    import tracemalloc

    raw = _nested(100, size=400_000)
    tracemalloc.start()
    try:
        found = _read(raw)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert found.attachments[0].size > 400_000
    assert peak < 12 * len(raw)


def test_the_size_of_each_mail_inside_is_that_of_its_content() -> None:
    parsed = ParsedMessage(_nested(5))
    assert [a.size for a in parsed.attachments] == [
        len(a.payload) for a in parsed.attachments
    ]
    assert len({a.size for a in parsed.attachments}) == 6


def test_containers_by_the_hundreds_still_show_the_headers() -> None:
    raw = b"Subject: deep\nMIME-Version: 1.0\n"
    for level in range(1500):
        raw += b'Content-Type: multipart/mixed; boundary="b%d"\n\n--b%d\n' % (
            level,
            level,
        )
    found = _read(raw + b"Content-Type: text/plain\n\nx\n")
    assert found.subject == "deep"
