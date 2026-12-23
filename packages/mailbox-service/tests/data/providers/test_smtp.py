"""The SMTP module, and accounts that can send (CONCEPT 5, 6.1)."""

from __future__ import annotations

import base64
import smtplib
import socket

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.protocols import smtp
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.protocols.smtp import (
    Server,
    SmtpLogin,
    SmtpSession,
)
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.errors import (
    BadRequestError,
    OutcomeUnknownError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)

from ...imap_fake import FakeMailBox
from ...smtp_fake import FakeSmtpConnection, FakeSmtpServer

SERVER = Server("smtp.example.com", 465, "tls")
LOGIN = SmtpLogin("me@example.com", "secret")


def session(fake: FakeSmtpServer) -> SmtpSession:
    return SmtpSession(SERVER, connection_factory=fake)


# --- the SMTP module ---------------------------------------------------------------


def test_verify_logs_in_and_out() -> None:
    fake = FakeSmtpServer()
    session(fake).verify(LOGIN)
    assert fake.calls == [
        ("connect", "smtp.example.com", 465, "tls"),
        ("login", "me@example.com"),
        ("quit",),
    ]


def test_a_rejected_login() -> None:
    fake = FakeSmtpServer(password="other")
    with pytest.raises(ProviderAuthError):
        session(fake).verify(LOGIN)
    assert fake.calls[-1] == ("quit",)


def test_a_login_refused_for_now_is_no_rejection() -> None:
    fake = FakeSmtpServer(
        login_refusal=(454, b"4.7.0 Temporary authentication failure")
    )
    with pytest.raises(ProviderUnavailableError, match="for now"):
        session(fake).verify(LOGIN)


def test_a_password_beyond_ascii_is_refused_without_naming_it() -> None:
    fake = FakeSmtpServer(password="pässwort")
    with pytest.raises(BadRequestError, match="beyond ASCII") as refused:
        session(fake).verify(SmtpLogin("me@example.com", "pässwort"))
    assert "ä" not in refused.value.message
    assert ("login", "me@example.com") not in fake.calls


def test_a_refused_xoauth2_token_is_a_rejected_login() -> None:
    fake = FakeSmtpServer(password="fresh token")
    with pytest.raises(ProviderAuthError):
        session(fake).verify(SmtpLogin("me@example.com", "stale", "xoauth2"))


def test_a_challenge_that_is_no_base64_is_the_servers_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """smtplib decodes what a 334 carries."""

    def auth(self: FakeSmtpConnection, *args: object, **kwargs: object) -> None:
        base64.decodebytes(b"abc")

    monkeypatch.setattr(FakeSmtpConnection, "auth", auth)
    with pytest.raises(ProviderError, match="cannot be read"):
        session(FakeSmtpServer()).verify(SmtpLogin("me@example.com", "t", "xoauth2"))


@pytest.mark.parametrize("code", [-1, 200, 354, 999])
def test_an_answer_to_the_message_that_is_none_is_unclear(code: int) -> None:
    """The message is on the wire: only a 250 says it was taken, only a
    4xx or a 5xx that it was not."""
    fake = FakeSmtpServer(answers={"data": (code, b"age")})
    with pytest.raises(OutcomeUnknownError):
        session(fake).send(LOGIN, "me@example.com", ["you@example.com"], b"x")


def test_an_answer_longer_than_smtplib_reads_is_unclear() -> None:
    fake = FakeSmtpServer()
    fake.data_failure = smtplib.SMTPResponseException(500, "Line too long.")
    with pytest.raises(OutcomeUnknownError):
        session(fake).send(LOGIN, "me@example.com", ["you@example.com"], b"x")
    # Refused before the message was sent: nothing went out.
    fake.data_failure = smtplib.SMTPDataError(554, b"no")
    with pytest.raises(ProviderError) as refused:
        session(fake).send(LOGIN, "me@example.com", ["you@example.com"], b"x")
    assert not isinstance(refused.value, OutcomeUnknownError)


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        ((552, b"5.3.4 Message size exceeds 25 MB"), r"\(552\): 5.3.4 Message size"),
        ((550, b"5.7.1 not\r\nby\x1b policy"), r"\(550\): 5.7.1 not by policy$"),
        ((530, b"x" * 5000), r"\(530\): x{300}$"),
        ((553, b"no"), "refused the sender 'me@example.com'"),
        ((550, b"5.1.8 unknown"), "refused the sender 'me@example.com'"),
    ],
)
def test_a_refusal_at_mail_from_says_what_it_is_about(
    answer: tuple[int, bytes], said: str
) -> None:
    """A server learns the size there, and may refuse by its policy."""
    fake = FakeSmtpServer(answers={"mail": answer})
    with pytest.raises(BadRequestError, match=said):
        session(fake).send(LOGIN, "me@example.com", ["you@example.com"], b"x")


def test_the_answer_to_the_message_may_take_longer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Through smtplib itself, over a pair of sockets: how long each answer
    is waited for."""
    ours, far = socket.socketpair()
    ours.settimeout(7)
    waits: list[tuple[int, float | None]] = []
    real = smtplib.SMTP.getreply

    def getreply(self: smtplib.SMTP) -> tuple[int, bytes]:
        waited = self.sock.gettimeout()
        code, answer = real(self)
        waits.append((code, waited))
        return code, answer

    monkeypatch.setattr(smtplib.SMTP, "getreply", getreply)
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: ours)
    with far:
        far.sendall(b"220 hi\r\n354 go on\r\n250 taken\r\n221 bye\r\n")
        server = Server("smtp.example.com", 587, "starttls")
        connection = smtp._Plain(server.line, "smtp.example.com", 587, timeout=7)
        assert connection.data(b"Subject: Hi\r\n\r\nHi\r\n") == (250, b"taken")
        connection.quit()
    assert waits == [(220, 7), (354, 7), (250, smtp.LAST_ANSWER), (221, 7)]


def test_xoauth2() -> None:
    fake = FakeSmtpServer(password="token")
    session(fake).verify(SmtpLogin("me@example.com", "token", "xoauth2"))
    assert ("auth", "XOAUTH2") in fake.calls


def test_send_reports_refused_recipients() -> None:
    fake = FakeSmtpServer(refuse={"nobody@example.com"})
    refused = session(fake).send(
        LOGIN, "me@example.com", ["you@example.com", "nobody@example.com"], b"raw"
    )
    assert refused == ["nobody@example.com"]
    assert fake.sent[0].recipients == ["you@example.com"]


def test_domains_go_in_punycode_and_a_unicode_local_part_needs_smtputf8() -> None:
    fake = FakeSmtpServer()
    refused = session(fake).send(
        LOGIN, "me@bücher.example", ["du@bücher.example"], b"x"
    )
    assert refused == []
    assert (fake.sent[0].sender, fake.sent[0].recipients, fake.sent[0].options) == (
        "me@xn--bcher-kva.example",
        ["du@xn--bcher-kva.example"],
        [],
    )
    with pytest.raises(BadRequestError, match="SMTPUTF8"):
        session(fake).send(LOGIN, "me@example.com", ["jürgen@example.com"], b"x")
    fake.extensions.add("smtputf8")
    session(fake).send(LOGIN, "me@example.com", ["jürgen@example.com"], b"x")
    assert fake.sent[-1].options == ["SMTPUTF8"]


def test_send_with_every_recipient_refused() -> None:
    fake = FakeSmtpServer(refuse={"nobody@example.com"})
    with pytest.raises(BadRequestError, match="refused every recipient"):
        session(fake).send(LOGIN, "me@example.com", ["nobody@example.com"], b"raw")


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (OSError("refused"), ProviderUnavailableError),
        (TimeoutError(), ProviderUnavailableError),
        (smtplib.SMTPServerDisconnected("gone"), ProviderUnavailableError),
        (smtplib.SMTPConnectError(421, b"busy"), ProviderError),
    ],
)
def test_connection_failures(failure: Exception, error: type[Exception]) -> None:
    with pytest.raises(error):
        session(FakeSmtpServer(failure=failure)).verify(LOGIN)


# --- accounts with an SMTP server ----------------------------------------------------


IMAP_SETTINGS = {"host": "imap.example.com", "username": "me@example.com"}


def imap(settings: dict[str, object], smtp: FakeSmtpServer) -> ImapProvider:
    return ImapProvider(
        settings,
        lambda field: SecretStr("secret"),
        session_factory=lambda s: ImapSession(s, client_factory=FakeMailBox()),
        smtp_factory=lambda server: SmtpSession(server, connection_factory=smtp),
    )


def test_smtp_security_must_encrypt() -> None:
    with pytest.raises(BadRequestError, match="smtp_security"):
        imap(
            {**IMAP_SETTINGS, "smtp_host": "smtp.x", "smtp_security": "none"},
            FakeSmtpServer(),
        )


async def test_verify_checks_smtp_too() -> None:
    smtp = FakeSmtpServer(password="other")
    provider = imap({**IMAP_SETTINGS, "smtp_host": "smtp.example.com"}, smtp)
    with pytest.raises(ProviderAuthError):
        await provider.verify()
    assert ("connect", "smtp.example.com", 465, "tls") in smtp.calls


async def test_starttls_on_587_and_an_own_login() -> None:
    smtp = FakeSmtpServer()
    provider = imap(
        {
            **IMAP_SETTINGS,
            "smtp_host": "smtp.example.com",
            "smtp_security": "starttls",
            "smtp_username": "sender",
        },
        smtp,
    )
    await provider.verify()
    assert ("connect", "smtp.example.com", 587, "starttls") in smtp.calls
    assert ("login", "sender") in smtp.calls


@pytest.mark.parametrize("odd", ["boss(x)@partner.example", "a:b@partner.example"])
def test_an_address_smtplib_would_read_otherwise_is_not_sent_to(odd: str) -> None:
    """The envelope is what the grant was held to and the audit keeps."""
    fake = FakeSmtpServer()
    for envelope in (("me@example.com", [odd]), (odd, ["you@example.com"])):
        with pytest.raises(BadRequestError, match="no address"):
            session(fake).send(LOGIN, *envelope, b"Subject: x\r\n\r\nhi\r\n")
    assert fake.calls == []
    for plain in ("o'brien+x@partner.example", "a.b_c-d@partner.example"):
        session(fake).send(LOGIN, "me@example.com", [plain], b"Subject: x\r\n\r\n")


@pytest.mark.parametrize("step", ["mail", "rcpt", "data"])
def test_a_refusal_for_now_is_no_refusal_for_good(step: str) -> None:
    """A greylisting or a full disk: the outbox tries again."""
    fake = FakeSmtpServer(answers={step: (451, b"4.7.1 greylisted")})
    with pytest.raises(ProviderUnavailableError, match="for now \\(451\\)") as raised:
        session(fake).send(LOGIN, "me@example.com", ["you@example.com"], b"Hi\r\n")
    assert not isinstance(raised.value, OutcomeUnknownError)
    fake = FakeSmtpServer(answers={step: (550, b"5.7.1 no")})
    with pytest.raises((BadRequestError, ProviderError)) as raised:
        session(fake).send(LOGIN, "me@example.com", ["you@example.com"], b"Hi\r\n")
    assert not isinstance(raised.value, ProviderUnavailableError)
