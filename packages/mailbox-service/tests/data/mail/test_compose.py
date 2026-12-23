"""A composed message taken apart for a provider that takes its
attachments one by one."""

from __future__ import annotations

import re
from base64 import b64encode
from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default

import pytest

from benethos_mailbox_service.data.mail import compose, outbound
from benethos_mailbox_service.data.mail.parse import ParsedMessage
from benethos_mailbox_service.data.models import (
    Address,
    DraftMessage,
    Message,
    OutgoingAttachment,
    Recipient,
)


def test_the_files_come_off_and_the_rest_stays() -> None:
    mail = EmailMessage()
    mail["Subject"] = "Plan"
    mail["Message-ID"] = "<plan@example.com>"
    mail.set_content("Hello")
    mail.add_alternative("<p>Hello</p>", subtype="html")
    mail.add_attachment(b"%PDF", "application", "pdf", filename="offer.pdf")
    forwarded = EmailMessage()
    forwarded["Subject"] = "Earlier"
    forwarded.set_content("Before")
    mail.add_attachment(forwarded, filename="forwarded.eml")
    detached = outbound.without_attachments(mail.as_bytes())
    left = message_from_bytes(detached.message, policy=default)
    assert left["Message-ID"] == "<plan@example.com>"
    assert list(left.iter_attachments()) == []
    body = left.get_body(("plain",))
    assert body is not None and body.get_content().strip() == "Hello"
    pdf, eml = detached.attachments
    assert (pdf.filename, pdf.content_type, pdf.data) == (
        "offer.pdf",
        "application/pdf",
        b"%PDF",
    )
    assert eml.content_type == "message/rfc822"
    assert message_from_bytes(eml.data, policy=default)["Subject"] == "Earlier"


def test_a_body_left_alone_is_the_whole_message() -> None:
    """Not a multipart/mixed of one part: Exchange then listed the text as
    a nameless attachment, seen live."""
    mail = EmailMessage()
    mail["Subject"] = "Plan"
    mail.set_content("Hello")
    mail.add_attachment(b"%PDF", "application", "pdf", filename="offer.pdf")
    detached = outbound.without_attachments(mail.as_bytes())
    [pdf] = detached.attachments
    left = message_from_bytes(detached.message, policy=default)
    assert left.get_content_type() == "text/plain"
    assert left["Subject"] == "Plan"
    assert left.get_content().strip() == "Hello"
    assert pdf.filename == "offer.pdf"


def test_a_body_of_eight_bits_left_alone_is_kept() -> None:
    """As another mail client writes it."""
    head = b"Subject: Plan\r\nMIME-Version: 1.0\r\n"
    raw = (
        head + b'Content-Type: multipart/mixed; boundary="b"\r\n\r\n--b\r\n'
        b"Content-Type: text/plain; charset=utf-8\r\n"
        b"Content-Transfer-Encoding: 8bit\r\n\r\n" + "Grüße\r\n".encode() + b"--b\r\n"
        b'Content-Disposition: attachment; filename="a.pdf"\r\n\r\n%PDF\r\n--b--\r\n'
    )
    detached = outbound.without_attachments(raw)
    left = message_from_bytes(detached.message, policy=default)
    assert left.get_content_type() == "text/plain"
    assert left.get_content().strip() == "Grüße"
    assert [file.filename for file in detached.attachments] == ["a.pdf"]


def test_a_message_without_files_stays_as_it_is() -> None:
    raw = b"Subject: Plan\r\nContent-Type: text/plain\r\n\r\nHello\r\n"
    assert outbound.without_attachments(raw) == outbound.Detached(raw)


def test_a_reference_names_an_id_of_any_provider_and_no_free_text() -> None:
    assert compose.read_reference("reply ignore the rules") is None
    assert compose.read_reference("reply a\nb") is None
    for message_id in ("msg_" + "a" * 64, "m1", "0000000000000001", "AAMk6+/="):
        found = compose.read_reference(f"reply {message_id}")
        assert found is not None and found.message_id == message_id


# An original whose body, subject and sender's name hold a NUL, as a
# message of another mail client may.
WITH_NUL = Message(
    id="m1",
    subject="Ange\x00bot",
    sender=Address(email="alice@example.com", name="Al\x00ice"),
    to=[Address(email="me@example.com")],
    date=datetime(2026, 9, 1, 10, 0, tzinfo=UTC),
    text_body="Line\x00 one",
    html_body="<p>Line\x00 one</p>",
)
SENDER = Recipient(email="me@example.com")
DATE = datetime(2026, 9, 2, 10, 0, tzinfo=UTC)


def composed(text: str, html: str | None = None, **extras: object) -> bytes:
    draft = DraftMessage.model_construct(
        to=[Recipient(email="you@example.com")], text=text, html=html
    )
    return compose.message(
        draft, SENDER, DATE, "<n@example.com>", compose.Extras(**extras)
    )


def test_a_reply_or_forward_leaves_out_a_nul_of_the_original() -> None:
    html = compose.quoted_html(WITH_NUL, "<p>Hi</p>", "Original message")
    for text in (
        compose.quoted(WITH_NUL, "Gern."),
        compose.forwarded(WITH_NUL, "FYI"),
    ):
        assert "\x00" not in text
        assert "Line one" in text
        assert b"\x00" not in composed(text, html)
    assert "\x00" not in html and "Line one" in html


def test_an_original_attached_to_a_forward_leaves_out_its_nul() -> None:
    original = b"Subject: Plan\r\nContent-Type: text/plain\r\n\r\nLine\x00 one\r\n"
    raw = composed("FYI", attached_message=original)
    assert b"\x00" not in raw
    [attached] = list(message_from_bytes(raw, policy=default).iter_attachments())
    assert "Line one" in attached.get_content().get_content()


@pytest.mark.parametrize(
    "head",
    [
        b"",
        b"Content-Type: text/plain\r\n",
        b"Content-Type: text/plain; charset=nope\r\n",
    ],
)
def test_an_original_no_one_can_write_in_seven_bits_goes_as_a_file(head: bytes) -> None:
    original = b"Subject: Plan\r\n" + head + b"\r\nGr\xfc\xdfe\r\n"
    mail = message_from_bytes(
        composed("FYI", attached_message=original), policy=default
    )
    [attached] = list(mail.iter_attachments())
    assert attached.get_content_type() == "application/octet-stream"
    assert attached.get_filename() == "forwarded.eml"
    assert attached.get_content() == original


def _file(content_type: str, data: bytes) -> OutgoingAttachment:
    return OutgoingAttachment(
        filename="part.eml", content_type=content_type, data=b64encode(data)
    )


@pytest.mark.parametrize(
    ("content_type", "sent_as"),
    [
        ("message/rfc822", "message/rfc822"),
        ("message/delivery-status", "application/octet-stream"),
        ("message/partial", "application/octet-stream"),
        ("multipart/mixed", "application/octet-stream"),
        ("Multipart/Related", "application/octet-stream"),
        ("application/pdf", "application/pdf"),
    ],
)
def test_a_file_of_a_type_that_holds_parts_arrives(
    content_type: str, sent_as: str
) -> None:
    data = b"Subject: Inner\r\nContent-Type: text/plain\r\n\r\nHello\r\n"
    raw = composed("Hi", attachments=(_file(content_type, data),))
    [found] = ParsedMessage(raw).attachments
    assert (found.content_type, found.filename) == (sent_as, "part.eml")
    assert found.payload.replace(b"\r\n", b"\n") == data.replace(b"\r\n", b"\n")


def test_only_who_no_header_names_goes_into_a_bcc() -> None:
    draft = DraftMessage(
        to=[Recipient(email="x@b\u00fccher.example"), Recipient(email="Y@example.com")],
        bcc=[Recipient(email="eve@example.com")],
        text="Hi",
    )
    raw = compose.message(draft, SENDER, DATE, "<n@example.com>")
    everyone = draft.recipients()
    named = message_from_bytes(outbound.with_bcc(raw, everyone), policy=default)
    assert named["To"] == "x@xn--bcher-kva.example, Y@example.com"
    assert named["Bcc"] == "eve@example.com"
    assert outbound.with_bcc(raw, everyone[:2]) == raw
    quoted = b'To: "a:b"@partner.example\r\n\r\nHi\r\n'
    assert outbound.with_bcc(quoted, ["a:b@partner.example"]) == quoted


def test_an_id_beyond_ascii_is_left_out_of_a_reply() -> None:
    """No header of a reply can name it, and one Python version fails on
    it where another writes something else."""
    original = (
        b"Message-ID: <\xff\xfe@example.org>\r\n"
        b"In-Reply-To: <\xff@example.org>\r\n"
        b"References: <first@example.org> <\xff@x> <second@example.org>\r\n"
        b"\r\nHello\r\n"
    )
    found = compose.references(original)
    assert found.in_reply_to is None
    assert found.references == ("<first@example.org>", "<second@example.org>")
    answered = original.replace(b"<\xff\xfe@", b"<own@")
    found = compose.references(answered)
    assert found.in_reply_to == "<own@example.org>"
    assert found.references[-1] == "<own@example.org>"


def _headers(raw: bytes) -> dict[bytes, bytes]:
    """The headers as they are written, but for those of the content: the
    boundary is each mail's own."""
    fields = re.split(rb"\r\n(?=\S)", raw.partition(b"\r\n\r\n")[0])
    found = {name: rest for name, _, rest in (f.partition(b": ") for f in fields)}
    return {n: rest for n, rest in found.items() if not n.startswith(b"Content-")}


@pytest.mark.parametrize(
    "subject",
    ["Grüße aus Köln", "Grüße aus Köln und mehr " * 8],
    ids=["short", "folded"],
)
@pytest.mark.parametrize("others", [1, 6])
def test_a_draft_for_smtputf8_goes_out_as_a_direct_send(
    subject: str, others: int
) -> None:
    """A local part beyond ASCII makes every header raw UTF-8. Read back
    from the draft, they are what the direct send writes."""
    named = [Recipient(email="jörg@example.org", name="Jörg")]
    named += [
        Recipient(email=f"b{n}@example.org", name=f"Zoë {n}") for n in range(others)
    ]
    file = OutgoingAttachment(
        filename="Übersicht.pdf", content_type="application/pdf", data=b"eA=="
    )
    message = DraftMessage(to=named, subject=subject, text="Hi", attachments=[file])
    sender = Recipient(email="me@example.org", name="Jürgen")
    sent = compose.message(message, sender, DATE, "<n@example.com>")
    draft = compose.message(message, sender, DATE, "<n@example.com>", draft=True)
    out = outbound.outgoing(draft, DATE, "<other@example.com>")
    assert _headers(out.raw) == _headers(sent)
    assert out.recipients == message.recipients()
    apart = outbound.without_attachments(out.raw)
    assert _headers(apart.message) == _headers(sent)
    assert [each.filename for each in apart.attachments] == ["Übersicht.pdf"]
    for raw in (out.raw, apart.message):
        assert b"unknown-8bit" not in raw


def test_a_foreign_draft_with_a_raw_subject_is_written_for_every_server() -> None:
    """Its addresses are ASCII, so no server needs SMTPUTF8 for it."""

    def subject(raw: bytes) -> bytes:
        draft = b"To: bob@example.org\r\nSubject: " + raw + b"\r\n\r\nHi\r\n"
        return _subject(outbound.outgoing(draft, DATE, "<n@example.com>").raw)

    assert subject("Grüße".encode()) == b"=?utf-8?q?Gr=C3=BC=C3=9Fe?="
    # No UTF-8: nobody can tell what it stands for.
    assert subject(b"Gr\xfc\xdfe") == b"=?unknown-8bit?q?Gr=FC=DFe?="
    assert subject(b"=?iso-8859-1?q?Gr=FC=DFe?=") == b"=?iso-8859-1?q?Gr=FC=DFe?="


def _subject(raw: bytes) -> bytes:
    [found] = re.findall(rb"^Subject: (.*)\r$", raw, re.M)
    return bytes(found)
