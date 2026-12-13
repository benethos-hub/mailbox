"""A composed message taken apart for a provider that takes its
attachments one by one."""

from __future__ import annotations

from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default

from benethos_mailbox_service.data.mail import compose
from benethos_mailbox_service.data.models import (
    Address,
    DraftMessage,
    Message,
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
    detached = compose.without_attachments(mail.as_bytes())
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
    detached = compose.without_attachments(mail.as_bytes())
    [pdf] = detached.attachments
    left = message_from_bytes(detached.message, policy=default)
    assert left.get_content_type() == "text/plain"
    assert left["Subject"] == "Plan"
    assert left.get_content().strip() == "Hello"
    assert pdf.filename == "offer.pdf"


def test_a_message_without_files_stays_as_it_is() -> None:
    raw = b"Subject: Plan\r\nContent-Type: text/plain\r\n\r\nHello\r\n"
    assert compose.without_attachments(raw) == compose.Detached(raw)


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
