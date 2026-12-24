"""A step towards a mail server ends as a whole, however slowly the server
sends: over real sockets, since only they show that the read ends."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from typing import Any

import anyio
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.protocols import (
    ImapSession,
    Pop3Session,
    Server,
    SmtpLogin,
    SmtpSession,
    bounded,
    step_over,
)
from benethos_mailbox_service.data.providers import mailserver
from benethos_mailbox_service.data.providers.guard import Guard, Timing
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.data.providers.imap.connect import probe
from benethos_mailbox_service.errors import (
    AccountChangedError,
    OutcomeUnknownError,
    ProviderUnavailableError,
)

BOUND = 0.3
# The drip outlasts every test. One that ends within the margin was ended
# by its bound: no test measures how fast the machine is.
MARGIN = 20.0
DRIP = 60.0


class Peer:
    """The far end: connections of this test land here, one after another."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.ends: list[socket.socket] = []
        self.first = b""  # sent at once
        # With a command named, each one before it is answered: the
        # library asks for the capabilities on some versions of Python
        # and reads them from the greeting on others.
        self.drips_from = b""
        self.stop = threading.Event()

        def create(address: Any, timeout: Any = None, *args: Any) -> socket.socket:
            ours, far = socket.socketpair()
            ours.settimeout(timeout)
            self.ends.append(far)
            threading.Thread(target=self._drips, args=(far,), daemon=True).start()
            return ours

        monkeypatch.setattr(socket, "create_connection", create)

    def _drips(self, far: socket.socket) -> None:
        until = time.monotonic() + DRIP
        try:
            far.sendall(self.first)
            if self.drips_from:
                self._answers(far)
            while time.monotonic() < until and not self.stop.wait(0.02):
                far.sendall(b"x")
        except OSError:
            return

    def _answers(self, far: socket.socket) -> None:
        for line in far.makefile("rb"):
            tag, command = line.split()[:2]
            if command == self.drips_from:
                return
            far.sendall(b"* CAPABILITY IMAP4REV1\r\n" + tag + b" OK done\r\n")


@pytest.fixture
def peer(monkeypatch: pytest.MonkeyPatch) -> Iterator[Peer]:
    found = Peer(monkeypatch)
    yield found
    found.stop.set()
    for end in found.ends:
        end.close()


def _server(security: str) -> Server:
    return Server("mail.example.org", 993, security)


def _smtp(security: str) -> Callable[[], Any]:
    login = SmtpLogin("me@example.org", "secret")
    return lambda: SmtpSession(_server(security)).verify(login)


STEPS: dict[str, Callable[[str], Callable[[], Any]]] = {
    "imap": lambda security: ImapSession(_server(security)).read_capabilities,
    "pop3": lambda security: Pop3Session(_server(security)).read_capabilities,
    "smtp": _smtp,
}


@pytest.mark.parametrize("protocol", STEPS)
@pytest.mark.parametrize("security", ["starttls", "tls"])
async def test_a_server_that_drips_ends_at_the_bound(
    peer: Peer, protocol: str, security: str
) -> None:
    # In the clear a greeting that never ends, over TLS a handshake record.
    peer.first = b"\x16\x03\x03\x40\x00" if security == "tls" else b""
    with (
        anyio.fail_after(BOUND + MARGIN),
        pytest.raises(ProviderUnavailableError, match="did not finish in time"),
    ):
        await bounded(STEPS[protocol](security), BOUND)


async def test_a_connection_kept_from_an_earlier_step_ends_as_well(
    peer: Peer,
) -> None:
    peer.first = b"* OK [CAPABILITY IMAP4REV1] ready\r\n"
    peer.drips_from = b"NOOP"
    session = ImapSession(
        _server("starttls"), client_factory=_in_the_clear, client_id=None
    )
    session._client = await bounded(lambda: _in_the_clear(session._server, 5.0), MARGIN)
    with (
        anyio.fail_after(BOUND + MARGIN),
        pytest.raises(ProviderUnavailableError, match="did not finish in time"),
    ):
        await bounded(session.noop, BOUND)
    session.logout()


def _in_the_clear(server: Server, timeout: float) -> Any:
    from benethos_mailbox_service.data.protocols.imap import session

    return session._Client(server.line, "192.0.2.1", 143, ssl=False, timeout=timeout)


async def test_a_step_over_is_not_tried_again(peer: Peer) -> None:
    session = ImapSession(_server("starttls"))
    guard = Guard(timing=Timing(sleep=lambda seconds: None))
    seen = []

    def step() -> None:
        try:
            session.read_capabilities()
        finally:
            seen.append(step_over())

    with pytest.raises(ProviderUnavailableError):
        await bounded(lambda: guard.attempts(step, drop=session.logout), BOUND)
    assert seen == [True] and len(peer.ends) == 1


async def test_what_a_step_answers_or_raises_comes_back() -> None:
    assert await bounded(lambda: 7, MARGIN) == 7
    assert not step_over()

    def fails(exc: Exception) -> Callable[[], None]:
        def step() -> None:
            raise exc

        return step

    for exc in (AccountChangedError(), OutcomeUnknownError("lost"), ValueError("x")):
        with pytest.raises(type(exc)) as caught:
            await bounded(fails(exc), MARGIN)
        assert caught.value is exc


async def _cancelled(step: Callable[[], Any], bound: float, grace: float) -> float:
    """How long a step under ``bound`` goes on once its task was
    cancelled."""
    began = time.monotonic()
    with anyio.move_on_after(0.05) as scope:
        with suppress(ProviderUnavailableError):
            await bounded(step, bound, grace=grace)
        await anyio.sleep(0)
    assert scope.cancelled_caught
    return time.monotonic() - began


async def test_a_cancel_ends_a_step_after_its_grace(peer: Peer) -> None:
    """A stop of the service waits for no server that drips."""
    assert await _cancelled(STEPS["imap"]("starttls"), DRIP, 0.1) < MARGIN


async def test_a_cancelled_step_ends_at_its_bound_all_the_same(peer: Peer) -> None:
    """A long grace, as a send has one, outlasts no bound."""
    assert 0.9 < await _cancelled(STEPS["smtp"]("starttls"), 1.0, DRIP) < MARGIN


async def test_a_send_has_a_grace_of_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At a stop of the service a send may go on for longer than any other
    step: one that comes to its end is better than one of unclear outcome."""
    graces: list[float] = []

    async def noted(step: Any, seconds: float, *, grace: float = 5.0) -> list[str]:
        graces.append(grace)
        return []

    monkeypatch.setattr(mailserver, "bounded", noted)
    settings = {"host": "mail.example.org", "username": "me@example.org"}
    adapter = ImapProvider(
        {**settings, "smtp_host": "mail.example.org"}, lambda field: SecretStr("s")
    )
    await adapter._send_smtp(b"Hi", "me@example.org", ["you@example.org"])
    assert graces == [mailserver.SEND_GRACE]


async def test_what_a_step_did_is_told_after_a_cancel() -> None:
    """The server answers, as it does nearly always: the step is done, and
    its caller learns what came of it."""
    done = []
    with anyio.move_on_after(0.05) as scope:
        done.append(await bounded(lambda: time.sleep(0.2) or 7, MARGIN))
        await anyio.sleep(1)
    assert done == [7] and scope.cancelled_caught

    def fails() -> None:
        time.sleep(0.2)
        raise OutcomeUnknownError("lost")

    with anyio.move_on_after(0.05), pytest.raises(OutcomeUnknownError):
        await bounded(fails, MARGIN)


async def test_a_probe_and_an_account_end_with_their_steps(
    peer: Peer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither holds a thread, or the account's turn, for as long as the
    server likes."""
    for name in ("PROBE_TIMEOUT", "WHOLE", "WHOLE_SEND"):
        monkeypatch.setattr(mailserver, name, BOUND)
    settings: dict[str, str | int | bool] = {
        "host": "mail.example.org",
        "username": "me@example.org",
        "security": "starttls",
        "smtp_host": "mail.example.org",
        "smtp_security": "starttls",
    }
    adapter = ImapProvider(
        settings,
        lambda field: SecretStr("secret"),
        timing=Timing(sleep=lambda seconds: None),
    )
    steps: list[Callable[[], Any]] = [
        lambda: probe("mail.example.org", 143, "starttls"),
        lambda: adapter.send(b"Hi", "me@example.org", ["you@example.org"]),
        adapter.list_folders,
    ]
    for step in steps:
        with (
            anyio.fail_after(BOUND + MARGIN),
            pytest.raises(ProviderUnavailableError, match="did not finish in time"),
        ):
            await step()
    # The server rests, as one that did not answer.
    with pytest.raises(ProviderUnavailableError, match="unreachable"):
        await adapter.list_folders()
    await adapter.close()
