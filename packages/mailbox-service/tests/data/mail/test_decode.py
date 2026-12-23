"""Whatever a mail claims about itself, what is read from it can be
written: into an answer, and into the database."""

from __future__ import annotations

from email.message import EmailMessage
from typing import Any

import pytest

from benethos_mailbox_service.data.mail import convert, parse, parts
from benethos_mailbox_service.data.mail.decode import decoded, header_text, writable
from benethos_mailbox_service.data.mail.parse import ParsedMessage
from benethos_mailbox_service.data.models import Message
from benethos_mailbox_service.errors import BadRequestError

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


@pytest.mark.parametrize(
    "content_type", ['text/plain; charset="x\x00y"', "text/plain; charset*=a\x00b'en'x"]
)
def test_a_charset_with_a_nul_names_none(content_type: str) -> None:
    """In the body and in a file."""
    head = b"Subject: x\r\nMIME-Version: 1.0\r\n"
    named = f"Content-Type: {content_type}\r\n".encode()
    body = "Grüße\r\n".encode()
    assert _read(head + named + b"\r\n" + body).text_body == "Grüße\r\n"
    disposed = b'Content-Disposition: attachment; filename="a.txt"\r\n'
    raw = head + named + disposed + b"\r\n" + body
    assert _read(raw).attachments
    [attached] = ParsedMessage(raw).attachments
    assert attached.payload == body


UMLAUTS = "ü Grüße üä"


@pytest.mark.parametrize(
    ("raw", "read"),
    [
        ("Grüße 中 =?utf-8?q?=C3=A4?=", "Grüße 中 ä"),
        (
            "=?utf-8?b?w7w=?= Grüße =?utf-8?b?w7w=?=\r\n =?utf-8?q?=C3=A4?=",
            "ü Grüße üä",
        ),
        # A character of two bytes over two words.
        ("ö =?utf-8?q?=C3?= =?utf-8?q?=A4?=", "ö ä"),
        ("ä =?no such=", "ä =?no such="),
        ("ä =?utf-8ä?q?x?=", "ä =?utf-8ä?q?x?="),
    ],
)
def test_raw_text_beside_an_encoded_word_is_read(raw: str, read: str) -> None:
    assert header_text(raw) == read
    found = _read(f"Subject: {raw}\r\nFrom: {raw} <a@example.org>\r\n\r\n".encode())
    assert found.subject == read
    assert found.sender is not None and found.sender.name == read


@pytest.mark.parametrize("break_", ["\r\n ", "\r\n\t", "\n "])
@pytest.mark.parametrize(
    ("raw", "read"),
    [
        ("A long line{}goes on", "A long line goes on"),
        ("Grüße{}an alle", "Grüße an alle"),
        ("=?utf-8?q?Gr=C3=BC=C3=9Fe?={}an alle", "Grüße an alle"),
        ("an{}=?utf-8?q?=C3=BC?={}=?utf-8?q?b?=", "an üb"),
        ("{}after the name", "after the name"),
    ],
)
def test_a_folded_header_reads_as_one_line(raw: str, read: str, break_: str) -> None:
    """RFC 5322, 2.2.3: the subject, a name and the name of a file."""
    folded = raw.replace("{}", break_)
    assert header_text(folded) == read
    head = f"Subject: {folded}\r\nFrom: {folded} <a@example.org>\r\n"
    found = _read(f"{head}To: {folded} <b@example.org>\r\n\r\n".encode())
    assert found.subject == read
    assert found.sender is not None and found.sender.name == read
    assert [a.name for a in found.to] == [read]


def test_a_folded_file_name_reads_as_one_line() -> None:
    raw = (
        b"Subject: x\r\nMIME-Version: 1.0\r\nContent-Type: application/pdf\r\n"
        b'Content-Disposition: attachment; filename="a long\r\n name.pdf"\r\n\r\nx\r\n'
    )
    assert [a.filename for a in _read(raw).attachments] == ["a long name.pdf"]


def test_a_break_a_sender_encoded_stays_in_the_subject() -> None:
    assert header_text("=?utf-8?q?One=0A_two?=") == "One\n two"
    assert _read(b"Subject: =?utf-8?q?One=0A_two?=\r\n\r\n").subject == "One\n two"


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


def test_a_mail_in_mails_is_written_level_by_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each byte once for the sizes and once for a file, however deep it
    lies. A whole written once more for each level took 18 seconds for 5
    MB at 125 levels."""
    written = 0
    own = parts._own

    def counted(mail: Any) -> Any:
        nonlocal written
        found = own(mail)
        assert found is not None
        written += sum(map(len, found[0]))
        return found

    monkeypatch.setattr(parts, "_own", counted)
    raw = _nested(150, size=100_000)
    found = ParsedMessage(raw).attachments
    assert len(raw) * 0.9 < written <= len(raw)
    assert [a.size for a in found] == sorted((a.size for a in found), reverse=True)
    assert found[-1].size > 100_000
    written = 0
    payload = found[0].payload
    assert payload.endswith(raw[-1000:]) and found[0].size == len(payload)
    assert written <= len(raw)


def test_a_mail_inside_that_cannot_be_written_is_refused_not_empty() -> None:
    inner = b"Subject: deep\nMIME-Version: 1.0\n"
    for level in range(parts.MAX_CONTAINERS + 1):
        inner += b'Content-Type: multipart/mixed; boundary="b%d"\n\n--b%d\n' % (
            level,
            level,
        )
    inner += b"Content-Type: text/plain\n\nx\n"
    head = b"Subject: x\nMIME-Version: 1.0\nContent-Type: message/rfc822\n\n"
    assert _read(head + inner).attachments
    [attached] = ParsedMessage(head + inner).attachments
    assert (attached.content_type, attached.size) == ("message/rfc822", 0)
    with pytest.raises(BadRequestError, match="cannot be read"):
        attached.payload  # noqa: B018 - reading it raises


def test_containers_by_the_hundreds_still_show_the_headers() -> None:
    raw = b"Subject: deep\nMIME-Version: 1.0\n"
    for level in range(1500):
        raw += b'Content-Type: multipart/mixed; boundary="b%d"\n\n--b%d\n' % (
            level,
            level,
        )
    found = _read(raw + b"Content-Type: text/plain\n\nx\n")
    assert found.subject == "deep"
