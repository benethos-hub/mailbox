"""An answer of a mail server that is longer than anything asked for is
not read to its end, whatever size the server states: over real sockets
and through the real libraries."""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from benethos_mailbox_service.data.protocols import ImapSession, Pop3Session, Server
from benethos_mailbox_service.data.protocols import pop3 as pop3_protocol
from benethos_mailbox_service.data.protocols.imap import session as imap_session
from benethos_mailbox_service.errors import ProviderError

SERVER = Server("mail.example.org", 143, "starttls")
CAP = 50_000
PREAUTH = b"* PREAUTH [CAPABILITY IMAP4REV1] ready\r\n"


class Peer:
    """Answers each line a client sends with what ``answers`` makes of it,
    and counts what it could send."""

    def __init__(self, greeting: bytes, answers: Callable[[bytes], Iterator[bytes]]):
        self.ours, self._far = socket.socketpair()
        self.ours.settimeout(5)
        self.sent = 0
        self._greeting, self._answers = greeting, answers
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        with self._far, self._far.makefile("rb") as lines:
            try:
                self._far.sendall(self._greeting)
                for line in lines:
                    for chunk in self._answers(line):
                        self._far.sendall(chunk)
                        self.sent += len(chunk)
            except OSError:
                return

    def done(self) -> None:
        self.ours.close()
        self._thread.join(5)


@pytest.fixture
def connect(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[Peer], None]]:
    peers = []

    def use(peer: Peer) -> None:
        peers.append(peer)
        monkeypatch.setattr(
            socket, "create_connection", lambda *args, **kwargs: peer.ours
        )

    yield use
    for peer in peers:
        peer.done()


def _imap(peer: Peer) -> ImapSession:
    session = ImapSession(SERVER)
    session._client = imap_session._Client(
        SERVER.line, "192.0.2.1", 143, ssl=False, timeout=5
    )
    session.select("INBOX")
    return session


def _in_imap(answer: Callable[[], Iterator[bytes]]) -> Callable[..., Iterator[bytes]]:
    def answers(line: bytes) -> Iterator[bytes]:
        tag = line.split(b" ")[0]
        if b"CAPABILITY" in line:
            yield b"* CAPABILITY IMAP4REV1\r\n"
        if b"EXAMINE" in line:
            yield b"* OK [UIDVALIDITY 7] valid\r\n"
        if b"FETCH" in line:
            yield from answer()
        yield tag + b" OK done\r\n"

    return answers


def _literal(size: int, times: int) -> Iterator[bytes]:
    for uid in range(1, times + 1):
        yield b"* %d FETCH (UID %d BODY[] {%d}\r\n" % (uid, uid, size)
        for _ in range(size // 1000):
            yield b"x" * 1000
        yield b")\r\n"


@pytest.mark.parametrize(("size", "times"), [(20_000_000, 1), (1000, 20_000)])
def test_imap_reads_no_literal_beyond_the_cap(
    connect: Callable[[Peer], None],
    monkeypatch: pytest.MonkeyPatch,
    size: int,
    times: int,
) -> None:
    """One that is too large, and many that are together."""
    monkeypatch.setattr(imap_session, "MAX_ANSWER_BYTES", CAP)
    peer = Peer(PREAUTH, _in_imap(lambda: _literal(size, times)))
    connect(peer)
    session = _imap(peer)
    with pytest.raises(ProviderError, match="more than an answer may hold"):
        session.messages.fetch_raw(1)
    session.logout()
    # What the sockets hold in between, no more.
    assert peer.sent < 5_000_000


def test_imap_counts_each_call_anew(
    connect: Callable[[Peer], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(imap_session, "MAX_ANSWER_BYTES", CAP)
    peer = Peer(PREAUTH, _in_imap(lambda: _literal(30_000, 1)))
    connect(peer)
    session = _imap(peer)
    for _ in range(3):
        assert len(session.messages.fetch_raw(1) or b"") == 30_000
    session.logout()


def _in_pop3(line: bytes, lines: int) -> Callable[[bytes], Iterator[bytes]]:
    def answers(asked: bytes) -> Iterator[bytes]:
        command = asked.split()[0].upper()
        if command == b"LIST":
            yield b"+OK 1 10\r\n"
        elif command in (b"RETR", b"TOP", b"UIDL"):
            yield b"+OK\r\n"
            for _ in range(lines // 1000):
                yield line * 1000
            yield b".\r\n"
        else:
            yield b"+OK\r\n"

    return answers


@pytest.mark.parametrize("line", [b"x" * 70 + b"\r\n", b"1 a\r\n"])
@pytest.mark.parametrize("asked", ["message", "headers", "unique_ids"])
def test_pop3_reads_no_answer_beyond_the_cap(
    connect: Callable[[Peer], None],
    monkeypatch: pytest.MonkeyPatch,
    line: bytes,
    asked: str,
) -> None:
    """Too many bytes, and too many lines of few."""
    monkeypatch.setattr(pop3_protocol, "MAX_ANSWER_BYTES", 700_000)
    monkeypatch.setattr(pop3_protocol, "MAX_ANSWER_LINES", 12_000)
    peer = Peer(b"+OK ready\r\n", _in_pop3(line, 2_000_000))
    connect(peer)
    session = Pop3Session(SERVER)
    session._connection = pop3_protocol._Plain(SERVER.line, "192.0.2.1", 110, timeout=5)
    number: list[Any] = [] if asked == "unique_ids" else [1]
    with pytest.raises(ProviderError, match="more than an answer may hold"):
        getattr(session, asked)(*number)
    session.logout()
    assert peer.sent < 5_000_000
