"""The IMAP adapter's login and connection: retries, pauses, rejected
logins, settings of ports and rates, and pacing."""

from __future__ import annotations

import imaplib
import logging
import ssl
import threading
from typing import Any

import anyio
import pytest
from imapclient.exceptions import ProtocolError

from benethos_mailbox_service.data.protocols.imap import ImapSession, Server
from benethos_mailbox_service.data.providers.guard import Guard, Pace, Timing
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.errors import (
    BadRequestError,
    NotSupportedError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)

from ...clocks import Seconds
from ...imap_fake import FakeMailBox
from .imap_adapter import INBOX, provider


async def test_one_login_for_many_calls(server: FakeMailBox) -> None:
    imap = provider(server)
    await imap.list_folders()
    await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    assert server.logins == 1
    await imap.close()
    assert ("logout",) in server.calls


async def test_wrong_password(server: FakeMailBox) -> None:
    server.password = "other"
    with pytest.raises(ProviderAuthError):
        await provider(server).list_folders()


def test_imap_with_oauth_waits_for_a_token_refresher(server: FakeMailBox) -> None:
    with pytest.raises(NotSupportedError, match="cannot renew the token"):
        provider(server, auth="xoauth2")
    with pytest.raises(BadRequestError, match="settings.auth"):
        provider(server, auth="kerberos")


def test_the_session_logs_in_with_xoauth2(server: FakeMailBox) -> None:
    # Kept for the refresher to come: the wire part works.
    server.password = "token"
    ImapSession(Server("h", 993, "tls"), client_factory=server).login_oauth(
        "me@example.com", "token"
    )
    assert ("xoauth2", "me@example.com") in server.calls


async def test_the_next_page_asks_the_server_for_older_uids_only(
    server: FakeMailBox,
) -> None:
    imap = provider(server)
    first = await imap.list_messages(INBOX, limit=2, cursor=None, search=None)
    assert first.next_cursor is not None
    second = await imap.list_messages(
        INBOX, limit=2, cursor=first.next_cursor, search=None
    )
    assert len(second.items) == 2
    assert not {m.id for m in first.items} & {m.id for m in second.items}
    searches = [c[1] for c in server.calls if c[0] == "search"]
    assert searches[-1][0] == "UID" and searches[-1][1].startswith("1:")


async def test_a_dropped_connection_is_retried_in_the_same_call(
    server: FakeMailBox,
) -> None:
    time = Seconds()
    imap = provider(server, time)
    await imap.list_folders()
    server.failures = [OSError("connection reset")]
    page = await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    assert len(page.items) == 1
    assert server.logins == 2
    assert time.sleeps == [0.5]


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ssl.SSLError("bad cert"), "TLS"),
        (imaplib.IMAP4.error("BAD"), "answered with an error"),
        # Never with the words of the library, which quote the server.
        (ProtocolError("Invalid BODYSTRUCTURE: b'a'"), "that cannot be read$"),
    ],
)
async def test_other_errors_are_not_retried(
    server: FakeMailBox, error: Exception, message: str
) -> None:
    time = Seconds()
    imap = provider(server, time)
    server.failures = [error]
    with pytest.raises(ProviderError, match=message) as caught:
        await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    assert not isinstance(caught.value, ProviderUnavailableError)
    assert time.sleeps == []
    # The next call works right away.
    await imap.list_messages(INBOX, limit=1, cursor=None, search=None)


async def test_an_unreachable_server_is_paused_and_the_pause_grows(
    server: FakeMailBox,
) -> None:
    time = Seconds()
    imap = provider(server, time)
    server.failures = [TimeoutError()] * 3
    with pytest.raises(ProviderUnavailableError, match="did not answer"):
        await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    assert time.sleeps == [0.5, 1.0]

    calls = len(server.calls)
    with pytest.raises(ProviderUnavailableError, match="next attempt in 30s"):
        await imap.list_folders()
    assert len(server.calls) == calls  # the server was left alone

    time.now += 30
    server.failures = [TimeoutError()] * 3
    with pytest.raises(ProviderUnavailableError):
        await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    with pytest.raises(ProviderUnavailableError, match="next attempt in 60s"):
        await imap.list_folders()

    time.now += 60
    await imap.list_folders()
    server.failures = [TimeoutError()] * 3
    with pytest.raises(ProviderUnavailableError):
        await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    with pytest.raises(ProviderUnavailableError, match="next attempt in 30s"):
        await imap.list_folders()  # the success in between reset the count


async def test_the_retries_and_the_rest_come_from_the_pace(
    server: FakeMailBox,
) -> None:
    time = Seconds()
    imap = provider(
        server,
        time,
        Pace(attempts=2, first_pause=10, longest_pause=15),
    )
    server.failures = [TimeoutError()] * 2
    with pytest.raises(ProviderUnavailableError, match="did not answer"):
        await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    assert time.sleeps == [0.5]
    with pytest.raises(ProviderUnavailableError, match="next attempt in 10s"):
        await imap.list_folders()
    time.now += 10
    server.failures = [TimeoutError()] * 2
    with pytest.raises(ProviderUnavailableError):
        await imap.list_messages(INBOX, limit=1, cursor=None, search=None)
    with pytest.raises(ProviderUnavailableError, match="next attempt in 15s"):
        await imap.list_folders()


async def test_a_wait_names_the_server(
    server: FakeMailBox, caplog: pytest.LogCaptureFixture
) -> None:
    imap = provider(server, Seconds(), Pace(per_minute=60, burst=1))
    with caplog.at_level(logging.DEBUG, logger="benethos_mailbox_service.common"):
        await imap.list_folders()
        await imap.list_folders()
    assert "paced requests to imap.example.com: waited" in caplog.text


def test_a_pause_of_the_mail_server_holds_no_send_back() -> None:
    time = Seconds()
    guard = Guard(Pace(per_minute=60), Timing(clock=time, sleep=time.sleep))

    def unreachable() -> None:
        raise ProviderUnavailableError("the server did not answer")

    with pytest.raises(ProviderUnavailableError):
        guard.attempts(unreachable, drop=lambda: None)
    with pytest.raises(ProviderUnavailableError, match="next attempt"):
        guard.check()
    assert guard.once(lambda: "sent") == "sent"


async def test_a_dropped_connection_during_the_login_is_no_rejection(
    server: FakeMailBox,
) -> None:
    server.login_failure = imaplib.IMAP4.abort("socket error: EOF")
    imap = provider(server)
    # Unavailable, so the guard tries again, and the second login succeeds.
    # A rejected credential would have been raised and blocked the account.
    await imap.list_folders()
    logins = [c for c in server.calls if c[0] == "login"]
    assert logins == [("login", "me@example.com")] * 2
    assert ("logout",) in server.calls
    assert server.logins == 1


@pytest.mark.parametrize(
    "refusal",
    [
        "b'[UNAVAILABLE] Temporary authentication failure.'",
        "b'[INUSE] Mailbox is locked by another session.'",
        "b'[LIMIT] Maximum number of connections exceeded.'",
        "b'[ALERT] Too many simultaneous connections.'",
        "b'Server busy, try again later.'",
    ],
)
async def test_a_login_refused_for_now_is_no_rejection(
    server: FakeMailBox, refusal: str
) -> None:
    server.login_failure = imaplib.IMAP4.error(refusal)
    imap = provider(server)
    # Unavailable, so the guard tries again, and the second login succeeds.
    await imap.list_folders()
    assert [c for c in server.calls if c[0] == "login"] == [
        ("login", "me@example.com")
    ] * 2


@pytest.mark.parametrize(
    "refusal",
    [
        "b'[AUTHENTICATIONFAILED] Too many failed logins, try again later.'",
        "b'[EXPIRED] The password has expired.'",
        "b'Login failed.'",
    ],
)
async def test_a_login_refused_for_good_blocks(
    server: FakeMailBox, refusal: str
) -> None:
    server.login_failure = imaplib.IMAP4.error(refusal)
    imap = provider(server)
    with pytest.raises(ProviderAuthError, match="rejected the login"):
        await imap.list_folders()
    with pytest.raises(ProviderAuthError, match="no new attempt"):
        await imap.list_folders()


def test_a_password_beyond_ascii_goes_by_sasl_plain(server: FakeMailBox) -> None:
    server.password = "pässwort"
    server.announced.append("AUTH=PLAIN")
    session = ImapSession(Server("h", 993, "tls"), client_factory=server)
    session.login("me@example.com", "pässwort")
    assert ("plain", "me@example.com") in server.calls
    assert ("login", "me@example.com") not in server.calls


def test_a_password_beyond_ascii_needs_auth_plain(server: FakeMailBox) -> None:
    server.password = "pässwort"
    session = ImapSession(Server("h", 993, "tls"), client_factory=server)
    with pytest.raises(BadRequestError, match="no AUTH=PLAIN") as refused:
        session.login("me@example.com", "pässwort")
    assert "ä" not in refused.value.message
    assert ("logout",) in server.calls


async def test_a_rejected_login_is_not_tried_again(server: FakeMailBox) -> None:
    server.password = "changed"
    imap = provider(server)
    with pytest.raises(ProviderAuthError, match="rejected the login"):
        await imap.list_folders()
    with pytest.raises(ProviderAuthError, match="no new attempt"):
        await imap.list_folders()
    assert [c for c in server.calls if c[0] == "login"] == [("login", "me@example.com")]

    server.password = "secret"
    await imap.verify()
    await imap.list_folders()


async def test_verify_with_a_still_wrong_password(server: FakeMailBox) -> None:
    server.password = "changed"
    imap = provider(server)
    with pytest.raises(ProviderAuthError):
        await imap.verify()
    with pytest.raises(ProviderAuthError, match="no new attempt"):
        await imap.list_folders()


@pytest.mark.parametrize("rate", ["fast", -5, 0, True, "inf"])
def test_a_rate_that_is_no_rate_is_refused(server: FakeMailBox, rate: object) -> None:
    with pytest.raises(BadRequestError, match="max_requests_per_minute"):
        provider(server, max_requests_per_minute=rate)


@pytest.mark.parametrize("key", ["port", "smtp_port"])
@pytest.mark.parametrize("port", ["imap", "99.5", 0, 70000, True])
def test_a_port_that_is_no_port_is_refused(
    server: FakeMailBox, key: str, port: object
) -> None:
    with pytest.raises(BadRequestError, match=f"settings.{key} must be a port"):
        provider(server, smtp_host="smtp.example.com", **{key: port})


def test_a_port_given_as_text(server: FakeMailBox) -> None:
    provider(server, port="993", smtp_host="smtp.example.com", smtp_port="465")


def test_a_rate_given_as_text(server: FakeMailBox) -> None:
    provider(server, max_requests_per_minute="30")


async def test_requests_are_paced(server: FakeMailBox) -> None:
    time = Seconds()
    imap = provider(server, time, max_requests_per_minute=60)
    for _ in range(10):
        await imap.list_folders()
    assert time.sleeps == []
    await imap.list_folders()
    assert time.sleeps == [pytest.approx(1.0)]


async def test_the_pace_of_the_service_is_the_default(server: FakeMailBox) -> None:
    time = Seconds()
    imap = provider(server, time, Pace(per_minute=30, burst=3))
    for _ in range(3):
        await imap.list_folders()
    assert time.sleeps == []
    await imap.list_folders()
    assert time.sleeps == [pytest.approx(2.0)]


async def test_an_account_rate_wins_over_the_pace(server: FakeMailBox) -> None:
    time = Seconds()
    imap = provider(
        server, time, Pace(per_minute=30, burst=1), max_requests_per_minute=60
    )
    await imap.list_folders()
    await imap.list_folders()
    assert time.sleeps == [pytest.approx(1.0)]


async def test_the_client_says_who_it_is_before_login(server: FakeMailBox) -> None:
    await provider(server).list_folders()
    names = [c[0] for c in server.calls]
    assert names.index("id") < names.index("login")
    sent = next(c for c in server.calls if c[0] == "id")
    assert sent[1]["name"] == "benethos-mailbox-service"


async def test_requests_that_wait_for_one_account_hold_no_thread() -> None:
    """The worker threads are shared: 40 requests waiting for a busy
    mailbox stopped every other account."""
    held, answered = threading.Event(), []

    class Busy(FakeMailBox):
        def search(self, *args: Any, **kwargs: Any) -> list[int]:
            held.wait(10)
            return super().search(*args, **kwargs)

    busy, other = provider(Busy()), provider(FakeMailBox())

    async def ask(adapter: ImapProvider) -> None:
        await adapter.list_messages(INBOX, limit=1, cursor=None, search=None)
        answered.append(adapter)

    try:
        async with anyio.create_task_group() as group:
            for _ in range(45):
                group.start_soon(ask, busy)
            await anyio.sleep(0.05)
            with anyio.fail_after(5):
                await ask(other)
            assert answered == [other]
            held.set()
    finally:
        held.set()
    assert len(answered) == 46
