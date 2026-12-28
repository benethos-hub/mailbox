"""What the IMAP adapter hands the sync worker: folder states, contents,
Message-ID headers and IDLE."""

from __future__ import annotations

from typing import Any

import pytest
from imapclient.imapclient import _parse_untagged_response

from benethos_mailbox_service.data.mail import ThreadHeaders
from benethos_mailbox_service.data.protocols.imap import ImapSession, Server
from benethos_mailbox_service.data.providers.imap import mappers
from benethos_mailbox_service.errors import (
    NotSupportedError,
    ProviderAuthError,
    ProviderUnavailableError,
)

from ...imap_fake import FakeMailBox, make_message
from .imap_adapter import provider

INBOX = mappers.folder_id("INBOX")
SENT = mappers.folder_id("Sent")


async def test_folder_states_change_when_messages_come_and_go(
    server: FakeMailBox,
) -> None:
    imap = provider(server)
    before = await imap.folder_states()
    # Archive is \Noselect and holds nothing.
    assert set(before) == {INBOX, SENT, mappers.folder_id("Archive/2026")}
    assert before[INBOX] == "7.10.6"

    server.add("INBOX", 10, make_message("New"))
    after_new = await imap.folder_states()
    assert after_new[INBOX] != before[INBOX]
    assert after_new[SENT] == before[SENT]

    del server.folders["INBOX"].messages[10]
    del server.folders["INBOX"].messages[1]
    assert (await imap.folder_states())[INBOX] != after_new[INBOX]
    # STATUS, never SELECT: a poll does not open the folders.
    assert not any(c[0] == "select" for c in server.calls)


async def test_folder_contents(server: FakeMailBox) -> None:
    imap = provider(server)
    ids = await imap.folder_contents(INBOX)
    assert ids == [mappers.message_id("INBOX", 7, uid) for uid in (1, 2, 3, 4, 5, 9)]


async def test_message_headers(server: FakeMailBox) -> None:
    server.add(
        "INBOX",
        20,
        make_message("Folded", extra_headers={}).replace(
            b"Message-ID: <", b"Message-ID:\n <", 1
        ),
    )
    server.add(
        "INBOX", 21, make_message("No id").replace(b"Message-ID:", b"X-Old-Id:", 1)
    )
    server.add(
        "INBOX",
        22,
        make_message(
            "Re: Folded",
            extra_headers={
                "In-Reply-To": "<b@example.com> (the message of Bob)",
                "References": "<a@example.com> <b@example.com>",
            },
        ).replace(b"<a@example.com> <b", b"<a@example.com>\n <b", 1),
    )
    imap = provider(server)
    wanted = [mappers.message_id("INBOX", 7, uid) for uid in (1, 20, 21, 22, 99)]
    found = await imap.message_headers(wanted)
    assert found[wanted[0]] == ThreadHeaders(f"<{abs(hash('Invoice 1'))}@example.com>")
    assert found[wanted[1]] == ThreadHeaders(f"<{abs(hash('Folded'))}@example.com>")
    assert found[wanted[2]] == ThreadHeaders()
    assert found[wanted[3]] == ThreadHeaders(
        f"<{abs(hash('Re: Folded'))}@example.com>",
        "<b@example.com>",
        ("<a@example.com>", "<b@example.com>"),
    )
    assert wanted[4] not in found  # gone
    fetches = [c for c in server.calls if c[0] == "fetch"]
    assert fetches and all(c[2] == "message-id" for c in fetches)


async def test_message_headers_in_batches(server: FakeMailBox) -> None:
    for uid in range(100, 550):
        server.add("Sent", uid, make_message(f"Sent {uid}"))
    imap = provider(server)
    wanted = [mappers.message_id("Sent", 1, uid) for uid in range(100, 550)]
    found = await imap.message_headers(wanted)
    assert len(found) == 450
    assert len([c for c in server.calls if c[0] == "fetch"]) == 3


async def test_message_headers_after_a_uidvalidity_change(
    server: FakeMailBox,
) -> None:
    imap = provider(server)
    assert await imap.message_headers([mappers.message_id("INBOX", 6, 1)]) == {}


# --- IDLE ------------------------------------------------------------------------


def session(box: FakeMailBox) -> ImapSession:
    session = ImapSession(Server("imap.example.com", 993, "tls"), client_factory=box)
    session.login("me@example.com", "secret")
    return session


def test_idle_reports_a_change() -> None:
    box = FakeMailBox()
    box.idle_script = [[(b"OK", b"Still here")], [(4, b"EXISTS"), (1, b"RECENT")]]
    assert session(box).idle(60, stopped=lambda: False) is True
    # "Still here" is no change. After the change, IDLE is ended with DONE.
    assert box.idle_script == []
    assert box.calls[-2:] == [("idle", "INBOX"), ("done",)]


@pytest.mark.parametrize(
    "line", [b"* 3 EXPUNGE", b"* 2 FETCH (FLAGS (\\Seen))", b"* VANISHED 5"]
)
def test_idle_changes(line: bytes) -> None:
    box = FakeMailBox()
    # Parsed the way IMAPClient hands IDLE responses over.
    box.idle_script = [[_parse_untagged_response(line)]]
    assert session(box).idle(60, stopped=lambda: False) is True


def test_idle_ends_after_the_timeout() -> None:
    box = FakeMailBox()
    now = [0.0]

    def clock() -> float:
        now[0] += 10
        return now[0]

    assert session(box).idle(25, stopped=lambda: False, clock=clock) is False
    assert ("done",) in box.calls


def test_idle_stops_when_asked() -> None:
    box = FakeMailBox()
    assert session(box).idle(600, stopped=lambda: True) is False
    assert ("done",) in box.calls


def test_idle_bye_is_a_lost_connection() -> None:
    box = FakeMailBox()
    box.idle_script = [[(b"BYE", b"Server shutting down")]]
    with pytest.raises(ProviderUnavailableError):
        session(box).idle(60, stopped=lambda: False)


class Ticking:
    """A clock that moves ``step`` seconds at each look."""

    def __init__(self, step: float) -> None:
        self.now, self.step = 0.0, step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def _counted(box: FakeMailBox) -> list[int]:
    """Each ``idle_check``, up to a number no test needs."""
    asked: list[int] = []
    real = box.idle_check

    def idle_check(timeout: float | None = None) -> list[tuple[Any, ...]]:
        asked.append(1)
        assert len(asked) < 100, "the server is asked without a pause"
        return real(timeout)

    box.idle_check = idle_check  # type: ignore[method-assign]
    return asked


def test_idle_on_a_connection_that_is_gone_ends() -> None:
    """The library answers nothing, at once, each time, as it did on a
    closed connection before 5.0. It was asked again and again for as long
    as the wait."""
    box = FakeMailBox()
    asked = _counted(box)
    with pytest.raises(ProviderUnavailableError, match="ended the connection"):
        session(box).idle(1500, stopped=lambda: False, clock=Ticking(0.001))
    assert len(asked) == 3


def test_idle_goes_on_after_half_a_line() -> None:
    """A live connection answers nothing at once as well, once."""
    box = FakeMailBox()
    asked = _counted(box)
    box.idle_script = [
        [],
        [],
        [(b"OK", b"Still here")],
        [],
        [],
        [(4, b"EXISTS")],
    ]
    found = session(box).idle(1500, stopped=lambda: False, clock=Ticking(0.001))
    assert found is True and len(asked) == 6


def test_a_change_between_two_waits_is_told_by_the_next() -> None:
    """The server tells it with the next command. Told before the answer to
    IDLE, the library would take it for a failure."""
    box = FakeMailBox()
    box.idle_script = [[(4, b"EXISTS")]]
    waiting = session(box)
    assert waiting.idle(60, stopped=lambda: False) is True
    # A fresh connection needs no question, one that waited is asked.
    assert ("noop",) not in box.calls
    box.noop = lambda: (b"done", [(5, b"EXISTS")])  # type: ignore[method-assign]
    before = box.calls.count(("idle", "INBOX"))
    assert waiting.idle(60, stopped=lambda: False) is True
    assert box.calls.count(("idle", "INBOX")) == before


def test_a_change_told_as_the_wait_ends_counts() -> None:
    box = FakeMailBox()
    box.idle_done = lambda: (b"done", [(5, b"EXISTS")])  # type: ignore[method-assign]
    assert session(box).idle(60, stopped=lambda: True) is True


async def test_wait_for_change_uses_a_connection_of_its_own(
    server: FakeMailBox,
) -> None:
    server.idle_script = [[(7, b"EXISTS")]]
    imap = provider(server)
    await imap.list_folders()
    assert await imap.wait_for_change(60) is True
    assert server.logins == 2
    assert ("idle", "INBOX") in server.calls
    # The IDLE connection only looks: the inbox is opened read-only.
    assert ("select", "INBOX", True) in server.calls


async def test_wait_for_change_without_idle(server: FakeMailBox) -> None:
    server.announced = ["IMAP4REV1"]
    with pytest.raises(NotSupportedError):
        await provider(server).wait_for_change(60)


async def test_wait_for_change_with_a_rejected_login(
    server: FakeMailBox,
) -> None:
    server.password = "changed"
    imap = provider(server)
    with pytest.raises(ProviderAuthError):
        await imap.wait_for_change(60)
    # Like every other operation: no second attempt until verified.
    with pytest.raises(ProviderAuthError, match="before"):
        await imap.list_folders()


async def test_closed_provider_does_not_wait(server: FakeMailBox) -> None:
    imap = provider(server)
    await imap.close()
    assert await imap.wait_for_change(60) is False
    assert server.logins == 0
