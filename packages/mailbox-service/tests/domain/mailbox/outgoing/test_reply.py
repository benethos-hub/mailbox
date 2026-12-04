"""Reply and forward by reference (CONCEPT 6.4)."""

from __future__ import annotations

import base64
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default

import anyio
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.mail import ThreadHeaders, compose
from benethos_mailbox_service.data.models import (
    Address,
    Grant,
    Message,
    MessageReference,
    OutgoingMessage,
    ProviderType,
    Recipient,
)
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.protocols.smtp import SmtpSession
from benethos_mailbox_service.data.providers import (
    CredentialReader,
    ProviderSettings,
    Timing,
)
from benethos_mailbox_service.data.providers.imap import ImapProvider

from ....conftest import ADMIN, bearer_for, create_account, set_master_key
from ....imap_fake import FakeFolder, FakeMailBox, make_message
from ....smtp_fake import FakeSmtpServer

ORIGINAL = Message(
    id="m1",
    subject="Angebot",
    sender=Address(email="alice@example.com", name="Alice"),
    to=[Address(email="me@example.com")],
    date=datetime(2026, 9, 1, 10, 0, tzinfo=UTC),
    text_body="Line one\n\nLine three",
    html_body=None,
)

# --- formatting, pure -------------------------------------------------------------


@pytest.mark.parametrize(
    ("subject", "expected"),
    [("Angebot", "Re: Angebot"), ("RE: Angebot", "RE: Angebot"), (None, "Re:")],
)
def test_prefixed(subject: str | None, expected: str) -> None:
    assert compose.prefixed("Re:", subject) == expected


def test_references_carry_the_chain() -> None:
    raw = b"Message-ID: <3@x>\r\nReferences: <1@x> <2@x>\r\n\r\nbody"
    assert compose.references(raw) == ThreadHeaders(
        in_reply_to="<3@x>", references=("<1@x>", "<2@x>", "<3@x>")
    )


def test_references_folded_by_the_sender() -> None:
    raw = (
        b"Message-ID: <3@x>\r\nReferences: <1@x>\r\n <2@x>\r\n"
        b"In-Reply-To: <2@x>\r\n\r\nbody"
    )
    assert compose.references(raw) == ThreadHeaders(
        in_reply_to="<3@x>", references=("<1@x>", "<2@x>", "<3@x>")
    )


def test_references_from_in_reply_to_alone() -> None:
    raw = b"Message-ID: <3@x>\r\nIn-Reply-To: <2@x>\r\n\r\nbody"
    assert compose.references(raw) == ThreadHeaders(
        in_reply_to="<3@x>", references=("<2@x>", "<3@x>")
    )


def test_a_quote() -> None:
    text = compose.quoted(ORIGINAL, "Gern.")
    assert text == (
        "Gern.\n\nOn Tue, 01 Sep 2026 10:00:00 +0000, Alice <alice@example.com> "
        "wrote:\n> Line one\n>\n> Line three\n"
    )


def test_a_forward_block() -> None:
    text = compose.forwarded(ORIGINAL, "FYI")
    assert "---------- Forwarded message ----------" in text
    assert "From: Alice <alice@example.com>" in text
    assert "Subject: Angebot" in text
    assert text.endswith("Line one\n\nLine three\n")


def test_quoted_html_escapes_plain_text() -> None:
    original = ORIGINAL.model_copy(update={"text_body": "<script>x</script>"})
    html = compose.quoted_html(original, "<p>Hi</p>", "Original message")
    assert "&lt;script&gt;" in html
    assert "<script>" not in html


# --- through the service, against fake IMAP and SMTP servers ------------------------


@pytest.fixture
def smtp() -> FakeSmtpServer:
    return FakeSmtpServer()


@pytest.fixture
def box() -> FakeMailBox:
    box = FakeMailBox()
    box.folders["Sent"] = FakeFolder(flags=("\\Sent",))
    box.add(
        "INBOX",
        1,
        make_message(
            "Angebot",
            sender="Alice <alice@example.com>",
            to="me@example.com, bob@example.com",
            extra_headers={"Cc": "carol@example.com, me@example.com"},
            attachments=[("offer.pdf", "application/pdf", b"%PDF")],
        ),
    )
    return box


@pytest.fixture
def imap_smtp_services(
    box: FakeMailBox, smtp: FakeSmtpServer, monkeypatch: pytest.MonkeyPatch
) -> Services:
    set_master_key(monkeypatch)

    def factory(
        kind: ProviderType, settings: ProviderSettings, credentials: CredentialReader
    ) -> ImapProvider:
        return ImapProvider(
            settings,
            credentials,
            session_factory=lambda s: ImapSession(s, client_factory=box),
            smtp_factory=lambda server: SmtpSession(server, connection_factory=smtp),
            timing=Timing(sleep=lambda seconds: None),
        )

    imap_smtp_services = build_services(
        Settings(storage="memory"), provider_factory=factory
    )
    imap_smtp_services.vault.initialize()
    return imap_smtp_services


@pytest.fixture
def imap_smtp_account_id(imap_smtp_services: Services) -> str:
    return create_account(
        imap_smtp_services.accounts,
        ProviderType.IMAP,
        "me@example.com",
        settings={
            "host": "imap.example.com",
            "username": "me@example.com",
            "smtp_host": "smtp.example.com",
        },
        credentials={"password": SecretStr("secret")},
    ).id


async def original_id(imap_smtp_services: Services, imap_smtp_account_id: str) -> str:
    page = await imap_smtp_services.mailbox.list_messages(
        ADMIN, imap_smtp_account_id, folder_id=None, search=None, limit=5, cursor=None
    )
    return page.items[0].id


Sender = Callable[..., Awaitable[EmailMessage]]


@pytest.fixture
def send(
    imap_smtp_services: Services, smtp: FakeSmtpServer, imap_smtp_account_id: str
) -> Sender:
    """Sends through the service. The result is the message as the SMTP server
    got it."""

    async def run(reference: MessageReference, **fields: object) -> EmailMessage:
        await imap_smtp_services.mailbox.outgoing.send_message(
            ADMIN,
            imap_smtp_account_id,
            OutgoingMessage.model_validate({"reference": reference, **fields}),
        )
        mail = message_from_bytes(smtp.sent[-1].raw, policy=default)
        assert isinstance(mail, EmailMessage)
        return mail

    return run


def plain(mail: EmailMessage) -> str:
    """The text part, with the line ends a reader sees."""
    part = mail.get_body(("plain",))
    assert part is not None
    return str(part.get_content()).replace("\r\n", "\n")


async def test_reply(
    send: Sender,
    imap_smtp_services: Services,
    imap_smtp_account_id: str,
    box: FakeMailBox,
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(message_id=message_id, action="reply"),
        text="Danke!",
    )
    original_header = f"<{abs(hash('Angebot'))}@example.com>"
    assert mail["To"] == "Alice <alice@example.com>"
    assert mail["Cc"] is None
    assert mail["Subject"] == "Re: Angebot"
    assert mail["In-Reply-To"] == original_header
    assert mail["References"] == original_header
    body = plain(mail)
    assert body.startswith("Danke!\n\nOn ")
    assert "> Hello" in body
    # The original is marked answered, for other mail clients too.
    assert "\\Answered" in box.folders["INBOX"].messages[1][1]


async def test_the_send_says_whether_the_original_is_marked(
    imap_smtp_services: Services, imap_smtp_account_id: str, box: FakeMailBox
) -> None:
    outgoing = imap_smtp_services.mailbox.outgoing

    async def sent(**fields: object) -> bool | None:
        message = OutgoingMessage.model_validate(fields)
        result = await outgoing.send_message(ADMIN, imap_smtp_account_id, message)
        return result.original_marked

    to = [{"email": "bob@example.com"}]
    assert await sent(to=to, subject="Hi", text="Hello") is None
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    reply = {"message_id": message_id, "action": "reply"}
    assert await sent(reference=reply, text="Danke!") is True
    # A server that keeps no $Forwarded: the forward goes out unmarked.
    box.permanent_flags = ["\\Answered", "\\Seen", "\\Flagged"]
    await imap_smtp_services.adapters.learn(imap_smtp_account_id)
    forward = {"message_id": message_id, "action": "forward"}
    assert await sent(reference=forward, to=to, text="FYI") is False


async def test_reply_all_leaves_out_this_account(
    send: Sender,
    smtp: FakeSmtpServer,
    imap_smtp_services: Services,
    imap_smtp_account_id: str,
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(message_id=message_id, action="reply_all"),
    )
    assert mail["To"] == "Alice <alice@example.com>"
    assert mail["Cc"] == "bob@example.com, carol@example.com"
    recipients = smtp.sent[-1].recipients
    assert "me@example.com" not in recipients


async def test_named_recipients_win(
    send: Sender, imap_smtp_services: Services, imap_smtp_account_id: str
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(message_id=message_id, action="reply"),
        to=[Recipient(email="dave@example.com")],
        subject="Eigener Betreff",
    )
    assert mail["To"] == "dave@example.com"
    assert mail["Subject"] == "Eigener Betreff"


async def test_forward_inline_with_the_attachments(
    send: Sender,
    imap_smtp_services: Services,
    imap_smtp_account_id: str,
    box: FakeMailBox,
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(message_id=message_id, action="forward"),
        to=[Recipient(email="dave@example.com")],
        text="Zur Info",
    )
    assert mail["Subject"] == "Fwd: Angebot"
    assert mail["In-Reply-To"] is None
    body = plain(mail)
    assert "---------- Forwarded message ----------" in body
    [attachment] = list(mail.iter_attachments())
    assert attachment.get_filename() == "offer.pdf"
    assert attachment.get_content() == b"%PDF"
    assert "$Forwarded" in box.folders["INBOX"].messages[1][1]


async def test_forward_as_attachment(
    send: Sender, imap_smtp_services: Services, imap_smtp_account_id: str
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(
            message_id=message_id, action="forward", forward_as="attachment"
        ),
        to=[Recipient(email="dave@example.com")],
    )
    [attached] = list(mail.iter_attachments())
    assert attached.get_content_type() == "message/rfc822"
    inner = attached.get_content()
    assert inner["Subject"] == "Angebot"


def test_a_forward_needs_recipients(
    imap_smtp_services: Services, imap_smtp_account_id: str
) -> None:
    client = TestClient(create_app(Settings(storage="memory"), imap_smtp_services))
    message_id = anyio.run(original_id, imap_smtp_services, imap_smtp_account_id)
    answer = client.post(
        f"/v1/accounts/{imap_smtp_account_id}/send",
        json={"reference": {"message_id": message_id, "action": "forward"}},
        headers=bearer_for(
            imap_smtp_services,
            Grant(accounts=[imap_smtp_account_id], allow=["send", "mail.read"]),
        ),
    )
    assert answer.status_code == 400
    assert "recipient" in answer.json()["error"]["message"]


def test_answering_needs_the_right_to_read(
    imap_smtp_services: Services, imap_smtp_account_id: str
) -> None:
    client = TestClient(create_app(Settings(storage="memory"), imap_smtp_services))

    message_id = anyio.run(original_id, imap_smtp_services, imap_smtp_account_id)
    only_send = bearer_for(
        imap_smtp_services, Grant(accounts=[imap_smtp_account_id], allow=["send"])
    )
    answer = client.post(
        f"/v1/accounts/{imap_smtp_account_id}/send",
        json={"reference": {"message_id": message_id, "action": "reply"}},
        headers=only_send,
    )
    assert answer.status_code == 403
    assert "get_message" in answer.json()["error"]["message"]
    both = bearer_for(
        imap_smtp_services,
        Grant(accounts=[imap_smtp_account_id], allow=["send", "mail.read"]),
    )
    answer = client.post(
        f"/v1/accounts/{imap_smtp_account_id}/send",
        json={"reference": {"message_id": message_id, "action": "reply"}},
        headers=both,
    )
    assert answer.status_code == 200


async def test_a_reply_without_quote_keeps_the_thread(
    send: Sender,
    imap_smtp_services: Services,
    imap_smtp_account_id: str,
    box: FakeMailBox,
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(message_id=message_id, action="reply", quote=False),
        text="Danke!\n\n> quoted before",
    )
    assert mail["Subject"] == "Re: Angebot"
    assert mail["In-Reply-To"] == f"<{abs(hash('Angebot'))}@example.com>"
    assert plain(mail) == "Danke!\n\n> quoted before\n"
    assert "\\Answered" in box.folders["INBOX"].messages[1][1]


async def test_a_forward_without_quote_adds_nothing_of_the_original(
    send: Sender, imap_smtp_services: Services, imap_smtp_account_id: str
) -> None:
    message_id = await original_id(imap_smtp_services, imap_smtp_account_id)
    mail = await send(
        MessageReference(message_id=message_id, action="forward", quote=False),
        to=[Recipient(email="dave@example.com")],
        text="Mine",
    )
    assert mail["Subject"] == "Fwd: Angebot"
    assert "Forwarded message" not in plain(mail)
    assert list(mail.iter_attachments()) == []


# --- line breaks the original carries ---------------------------------------------


async def _id_of(
    imap_smtp_services: Services, imap_smtp_account_id: str, subject: str
) -> str:
    page = await imap_smtp_services.mailbox.list_messages(
        ADMIN, imap_smtp_account_id, folder_id=None, search=None, limit=10, cursor=None
    )
    [found] = [m for m in page.items if m.subject == subject]
    return found.id


async def test_a_reply_folds_a_line_separator_in_the_subject(
    send: Sender,
    imap_smtp_services: Services,
    imap_smtp_account_id: str,
    box: FakeMailBox,
) -> None:
    """A sender's subject may carry U+2028, which the standard library
    refuses in a header. The reply's subject is on one line."""
    subject = "Ang\u2028ebot"
    encoded = "=?utf-8?b?" + base64.b64encode(subject.encode()).decode() + "?="
    box.add("INBOX", 2, make_message(encoded))
    message_id = await _id_of(imap_smtp_services, imap_smtp_account_id, subject)
    mail = await send(MessageReference(message_id=message_id, action="reply"))
    assert mail["Subject"] == "Re: Ang ebot"


async def test_a_forward_folds_a_line_break_in_an_attachment_name(
    send: Sender,
    imap_smtp_services: Services,
    imap_smtp_account_id: str,
    box: FakeMailBox,
) -> None:
    # The standard library refuses to write such a name, so it is put into
    # the bytes afterwards, as a sender's software might.
    raw = make_message("Files", attachments=[("PLACEHOLDER", "text/plain", b"x")])
    assert raw.count(b'filename="PLACEHOLDER"') == 1
    box.add("INBOX", 2, raw.replace(b'"PLACEHOLDER"', b'"=?utf-8?q?a=0Ab.txt?="'))
    message_id = await _id_of(imap_smtp_services, imap_smtp_account_id, "Files")
    mail = await send(
        MessageReference(message_id=message_id, action="forward"),
        to=[Recipient(email="dave@example.com")],
    )
    [attachment] = list(mail.iter_attachments())
    assert attachment.get_filename() == "a b.txt"


@pytest.mark.parametrize("bad", ["a\u2028b", "a\x85b", "a\x0bb", "a\x0cb", "a\rb"])
def test_a_caller_may_not_write_a_line_break_into_a_header(bad: str) -> None:
    for field in ({"subject": bad}, {"to": [{"email": "a@x.example", "name": bad}]}):
        with pytest.raises(ValidationError):
            OutgoingMessage.model_validate(field)
    with pytest.raises(ValidationError):
        OutgoingMessage.model_validate(
            {"attachments": [{"filename": bad, "data": "eA=="}]}
        )
