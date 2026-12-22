"""A stand-in for ``smtplib.SMTP``: the calls the SMTP module makes,
answered from memory, with smtplib's own exceptions."""

from __future__ import annotations

import smtplib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Sent:
    sender: str
    recipients: list[str]
    raw: bytes
    options: list[str] = field(default_factory=list)


@dataclass
class FakeSmtpServer:
    """Shared by every connection of a test, like a server."""

    password: str = "secret"
    refuse: set[str] = field(default_factory=set)
    sent: list[Sent] = field(default_factory=list)
    calls: list[tuple[Any, ...]] = field(default_factory=list)
    failure: Exception | None = None
    # The server's answer to a login, whatever the password.
    login_refusal: tuple[int, bytes] | None = None
    extensions: set[str] = field(default_factory=set)
    # What DATA raises, as a connection that drops while the server takes
    # the message.
    data_failure: Exception | None = None
    # What the server answers a step, "mail", "rcpt" or "data", in place
    # of taking it.
    answers: dict[str, tuple[int, bytes]] = field(default_factory=dict)

    # the connection factory signature SmtpSession expects
    def __call__(self, server: Any, timeout: float) -> FakeSmtpConnection:
        self.calls.append(("connect", server.host, server.port, server.security))
        if self.failure is not None:
            raise self.failure
        return FakeSmtpConnection(self)


class FakeSmtpConnection:
    does_esmtp = True

    def __init__(self, server: FakeSmtpServer) -> None:
        self._server = server
        self._sender = ""
        self._options: list[str] = []
        self._recipients: list[str] = []

    def login(self, username: str, password: str) -> None:
        self._server.calls.append(("login", username))
        if self._server.login_refusal is not None:
            raise smtplib.SMTPAuthenticationError(*self._server.login_refusal)
        if password != self._server.password:
            raise smtplib.SMTPAuthenticationError(535, b"authentication failed")

    def ehlo_or_helo_if_needed(self) -> None:
        return None

    def auth(self, mechanism: str, answer: Any, initial_response_ok: bool) -> None:
        """Like smtplib against a server: a refused token gets a 334
        challenge with the reason, and smtplib gives up after five."""
        self._server.calls.append(("auth", mechanism))
        if f"auth=Bearer {self._server.password}" in answer():
            return
        for _ in range(5):
            if answer(b'{"status":"401","schemes":"bearer"}') == "":
                raise smtplib.SMTPAuthenticationError(535, b"invalid token")
        raise smtplib.SMTPException("Server AUTH mechanism infinite loop.")

    def has_extn(self, name: str) -> bool:
        return name.lower() in self._server.extensions

    def mail(self, sender: str, options: list[str] = ()) -> tuple[int, bytes]:  # type: ignore[assignment]
        self._sender, self._options, self._recipients = sender, list(options), []
        return self._server.answers.get("mail", (250, b"ok"))

    def rcpt(self, recipient: str, options: list[str] = ()) -> tuple[int, bytes]:  # type: ignore[assignment]
        if recipient in self._server.refuse:
            return 550, b"no such user"
        if "rcpt" in self._server.answers:
            return self._server.answers["rcpt"]
        self._recipients.append(recipient)
        return 250, b"ok"

    def data(self, raw: bytes) -> tuple[int, bytes]:
        if not raw.isascii():
            raise UnicodeEncodeError("ascii", raw.decode("latin-1"), 0, 1, "8bit")
        if self._server.data_failure is not None:
            raise self._server.data_failure
        if "data" in self._server.answers:
            return self._server.answers["data"]
        self._server.sent.append(
            Sent(self._sender, list(self._recipients), raw, self._options)
        )
        return 250, b"ok"

    def rset(self) -> tuple[int, bytes]:
        return 250, b"ok"

    def close(self) -> None:
        return None

    def quit(self) -> None:
        self._server.calls.append(("quit",))
