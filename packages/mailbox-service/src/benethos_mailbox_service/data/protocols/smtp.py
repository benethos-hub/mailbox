"""Sending over SMTP. The only module that imports ``smtplib``.

Used through ``sender.SmtpSender`` by the adapters that have no sending of
their own: IMAP and POP3. One connection per send: a session is not
kept open between sends. Every library error leaves this module as a
``MailboxServiceError``.
"""

from __future__ import annotations

import re
import smtplib
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from typing import Any

from ...errors import (
    BadRequestError,
    MailboxServiceError,
    OutcomeUnknownError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)
from ..mail import fields
from . import transport
from .steps import Line
from .transport import Server, refuse_line_ends, text

DEFAULT_PORTS = {"tls": 465, "starttls": 587}
# How long the answer to the message may take, in seconds: a server may
# scan and deliver it first. RFC 5321 4.5.3.2.6 asks for ten minutes.
LAST_ANSWER = 300.0
# What no address in MAIL FROM or RCPT TO may hold: a blank, which ends
# the path, or a control character. smtplib raises a ValueError for CR LF.
_NOT_IN_ADDRESS = re.compile(r"[\s\x00-\x1f\x7f]")

ConnectionFactory = Callable[[Server, float], Any]


@dataclass(frozen=True, slots=True)
class SmtpLogin:
    username: str
    secret: str
    auth: str = "password"  # or "xoauth2"


class _Patient(smtplib.SMTP):
    """Waits ``LAST_ANSWER`` seconds for the answer to the message, and as
    long as it was made to for every other."""

    def data(self, msg: Any) -> tuple[int, bytes]:
        waits = self.sock.gettimeout() if self.sock is not None else None
        try:
            return super().data(msg)
        finally:
            if self.sock is not None:
                self.sock.settimeout(waits)

    def getreply(self) -> tuple[int, bytes]:
        code, answer = super().getreply()
        if code == 354 and self.sock is not None:
            # The message follows, and then its answer.
            self.sock.settimeout(LAST_ANSWER)
        return code, answer


class _Encrypted(_Patient, smtplib.SMTP_SSL):
    """A connection over TLS. Its socket tells the line itself."""


class _Plain(_Patient):
    """A connection not encrypted yet, whose line hears of the socket
    before the greeting is read."""

    def __init__(self, line: Line, *args: Any, **kwargs: Any) -> None:
        self._line = line
        super().__init__(*args, **kwargs)

    def _get_socket(self, host: str, port: int, timeout: float) -> Any:
        made = super()._get_socket(host, port, timeout)  # type: ignore[misc]
        return self._line.opened(made)


def _default_connection(server: Server, timeout: float) -> Any:
    address, context = server.endpoint()
    if server.security == "tls":
        return _Encrypted(address, server.port, context=context, timeout=timeout)
    connection = _Plain(server.line, address, server.port, timeout=timeout)
    try:
        connection.starttls(context=context)
    except BaseException:
        connection.close()
        raise
    return connection


class SmtpSession:
    def __init__(
        self,
        server: Server,
        timeout: float = 30.0,
        connection_factory: ConnectionFactory = _default_connection,
    ) -> None:
        self._server = server.own_line()
        self._timeout = timeout
        self._factory = connection_factory

    def verify(self, login: SmtpLogin) -> None:
        """Log in and out again. Raises ``ProviderAuthError`` if the server
        rejects the credential."""
        with self._connected(login):
            pass

    def send(
        self, login: SmtpLogin, sender: str, recipients: list[str], raw: bytes
    ) -> list[str]:
        """Hand one message to the server. Returns the recipients it refused
        while it accepted others. If it accepts none, it raises.

        Domains go in punycode. A local part beyond ASCII needs SMTPUTF8
        of the server, else the message is refused before it is sent. So
        is a message with a NUL, which IMAP would refuse as its copy."""
        if b"\x00" in raw:
            raise BadRequestError("a message must not hold a NUL character")
        envelope = _envelope(sender, recipients)
        options = ["SMTPUTF8"] if any(not a.isascii() for a in envelope) else []
        with self._connected(login) as connection, translated():
            if options:
                connection.ehlo_or_helo_if_needed()
                if not connection.has_extn("smtputf8"):
                    raise BadRequestError(
                        "an address is not ASCII and the mail server does not "
                        "support SMTPUTF8"
                    )
            try:
                refused = _sendmail(connection, envelope[0], envelope[1:], raw, options)
            except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as exc:
                raise _not_taken(exc) from None
        return sorted(refused)

    @contextmanager
    def _connected(self, login: SmtpLogin) -> Iterator[Any]:
        with translated():
            connection = self._factory(self._server, self._timeout)
        try:
            with translated():
                if login.auth == "xoauth2":
                    # SASL XOAUTH2: user, bearer token, separated by ^A,
                    # which neither may hold.
                    refuse_line_ends(
                        login.username, login.secret, what="the user name or token"
                    )
                    if "\1" in login.username + login.secret:
                        raise BadRequestError(
                            "the user name or token holds a control character"
                        )
                    answer = f"user={login.username}\1auth=Bearer {login.secret}\1\1"
                    connection.ehlo_or_helo_if_needed()
                    # A server that refuses the token sends a challenge with
                    # the reason and wants an empty line back (RFC 7628
                    # 3.2.2), then answers 535.
                    connection.auth(
                        "XOAUTH2",
                        lambda challenge=None: answer if challenge is None else "",
                        initial_response_ok=True,
                    )
                else:
                    if not (login.username + login.secret).isascii():
                        # smtplib writes AUTH in ASCII alone.
                        raise BadRequestError(
                            "the user name or password goes beyond ASCII, "
                            "which the login to the mail server cannot carry"
                        )
                    connection.login(login.username, login.secret)
            yield connection
        finally:
            with suppress(smtplib.SMTPException, OSError):
                connection.quit()


def _envelope(sender: str, recipients: list[str]) -> list[str]:
    """The addresses as they go to the server, the sender first."""
    envelope = []
    for given in (sender, *recipients):
        address = "" if _NOT_IN_ADDRESS.search(given) else fields.wire_address(given)
        # smtplib takes an address apart once more, and for some forms,
        # such as "a(b)@c", writes another one than the grant was held to
        # and the audit keeps.
        if not address or smtplib.quoteaddr(address) != f"<{address}>":
            raise BadRequestError(f"{given!r} is no address the mail server can take")
        envelope.append(address)
    return envelope


def _not_taken(
    exc: smtplib.SMTPRecipientsRefused | smtplib.SMTPSenderRefused,
) -> MailboxServiceError:
    """A message nobody got: refused for now when the server says so of
    the sender or of one recipient, else for good."""
    if isinstance(exc, smtplib.SMTPSenderRefused):
        if _for_now(exc.smtp_code):
            return _refused_for_now(exc.smtp_code)
        if _about_the_sender(exc.smtp_code, _said(exc.smtp_error)):
            return BadRequestError(f"the mail server refused the sender {exc.sender!r}")
        # Such as a message larger than it takes, which it learns here.
        return BadRequestError(
            f"the mail server refused the message ({exc.smtp_code}): "
            f"{_said(exc.smtp_error)}"
        )
    for code, _ in exc.recipients.values():
        if _for_now(code):
            return _refused_for_now(code)
    return BadRequestError(
        "the mail server refused every recipient: " + ", ".join(sorted(exc.recipients))
    )


def _sendmail(
    connection: Any, sender: str, recipients: list[str], raw: bytes, options: list[str]
) -> dict[str, tuple[int, bytes]]:
    """``smtplib.SMTP.sendmail`` step by step, so a failure once DATA
    began is told apart: the server may have taken the message, and
    whether it did cannot be told. Every step before it sent nothing."""
    connection.ehlo_or_helo_if_needed()
    esmtp: list[str] = []
    if connection.does_esmtp:
        if connection.has_extn("size"):
            esmtp.append(f"size={len(raw)}")
        esmtp += options
    code, answer = connection.mail(sender, esmtp)
    if code != 250:
        _reset(connection, code)
        raise smtplib.SMTPSenderRefused(code, answer, sender)
    refused: dict[str, tuple[int, bytes]] = {}
    for recipient in recipients:
        code, answer = connection.rcpt(recipient, [])
        if code not in (250, 251):
            refused[recipient] = (code, answer)
        if code == 421:
            connection.close()
            raise smtplib.SMTPRecipientsRefused(refused)
    if len(refused) == len(recipients):
        connection.rset()
        raise smtplib.SMTPRecipientsRefused(refused)
    _hand_over(connection, raw)
    return refused


def _hand_over(connection: Any, raw: bytes) -> None:
    """DATA and the message. Once it is on the wire, only a clear answer
    says what became of it."""
    try:
        code, answer = connection.data(raw)
    except smtplib.SMTPDataError:
        raise  # refused before the message was sent
    except (smtplib.SMTPServerDisconnected, OSError) as exc:
        raise OutcomeUnknownError(
            f"the mail server dropped the connection while taking the message: {exc}"
        ) from None
    except smtplib.SMTPResponseException:
        raise _no_answer() from None  # a line longer than smtplib reads
    if code != 250 and not 400 <= code < 600:
        # Only a 250 says it was taken, only a 4xx or 5xx that it was not.
        connection.close()
        raise _no_answer()
    if code != 250:
        _reset(connection, code)
        raise smtplib.SMTPDataError(code, answer)


def _no_answer() -> OutcomeUnknownError:
    return OutcomeUnknownError(
        "the mail server answered the message with what is no answer of SMTP"
    )


def _reset(connection: Any, code: int) -> None:
    """As smtplib does after a refusal: 421 closes the connection."""
    if code == 421:
        connection.close()
    else:
        with suppress(smtplib.SMTPException, OSError):
            connection.rset()


def translated() -> AbstractContextManager[None]:
    """SMTP's errors as this project's."""
    return transport.translated(
        (smtplib.SMTPAuthenticationError, _login_refused),
        (
            smtplib.SMTPServerDisconnected,
            lambda exc: ProviderUnavailableError(
                f"the mail server dropped the connection: {exc}"
            ),
        ),
        (smtplib.SMTPResponseException, _answered),
        (
            smtplib.SMTPException,
            lambda exc: ProviderError(f"the mail server failed: {exc}"),
        ),
    )


def _for_now(code: int) -> bool:
    """Whether a refusal is one to try again later (RFC 5321 4.2.1), such
    as a greylisting, a full disk or too many messages at once."""
    return 400 <= code < 500


def _refused_for_now(code: int) -> ProviderUnavailableError:
    return ProviderUnavailableError(
        f"the mail server refused the message for now ({code})"
    )


# As much of a server's own words as an error carries.
_LONGEST_WORDS = 300


def _said(answer: bytes | str) -> str:
    """The words of a server for an error: on one line, without control
    characters, and not without end."""
    line = " ".join(text(answer).split())
    return "".join(c for c in line if c.isprintable())[:_LONGEST_WORDS]


def _about_the_sender(code: int, said: str) -> bool:
    """Whether a refusal at MAIL FROM is one of the address: by its code,
    or for a 550 by its enhanced one (RFC 3463, 5.1.x)."""
    return code in (501, 553) or (code == 550 and said.startswith("5.1."))


def _login_refused(exc: smtplib.SMTPAuthenticationError) -> MailboxServiceError:
    if _for_now(exc.smtp_code):
        # 454 4.7.0 and the like: try again later.
        return ProviderUnavailableError(
            f"the mail server refused the login for now ({exc.smtp_code})"
        )
    return ProviderAuthError("the mail server rejected the login")


def _answered(exc: smtplib.SMTPResponseException) -> MailboxServiceError:
    if _for_now(exc.smtp_code):
        return _refused_for_now(exc.smtp_code)
    return ProviderError(
        f"the mail server answered {exc.smtp_code}: {_said(exc.smtp_error)}"
    )
