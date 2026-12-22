"""Whose answer an error of the service is: a limit nobody waits for but a
worker, one account that cannot be reached, and the accounts granted."""

from __future__ import annotations

import httpx
import pytest

from benethos_mailbox_agents.errors import (
    AccountUnavailableError,
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox, asking

from ..agents_fake import ACCOUNT, FakeService, wire_message

REF = MessageRef(account_id=ACCOUNT, message_id="m1")


def _answers(status: int, code: str, wait: int | None = None) -> httpx.Response:
    headers = {} if wait is None else {"Retry-After": str(wait)}
    error = {"error": {"code": code, "message": "x"}}
    return httpx.Response(status, headers=headers, json=error)


async def test_a_limit_is_waited_out_by_a_worker_alone(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    """A page a person looks at, or ``status``, says at once that the
    service does not answer."""
    fake_service.instead = lambda _: _answers(429, "rate_limited", 30)
    with pytest.raises(MailboxUnavailableError, match="rate_limited"):
        await mailbox.headlines([REF])
    assert len(fake_service.requests) == 1

    waits: list[float] = []

    async def pause(seconds: float) -> None:
        waits.append(seconds)

    mailbox.pause = pause
    with pytest.raises(MailboxUnavailableError, match="rate_limited"):
        await mailbox.headlines([REF])
    assert waits == [30] * 5


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (502, "provider_error"),
        (503, "provider_unavailable"),
        # A sign-in stored under another key, or none.
        (500, "credential_unreadable"),
        (409, "credential_missing"),
    ],
)
async def test_an_account_that_cannot_be_reached_is_told_from_the_service(
    fake_service: FakeService, mailbox: Mailbox, status: int, code: str
) -> None:
    fake_service.instead = lambda _: _answers(status, code)
    with pytest.raises(AccountUnavailableError) as raised:
        await mailbox.message(REF)
    assert raised.value.account_id == ACCOUNT


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (500, "internal_error", MailboxUnavailableError),
        (503, "service_unavailable", MailboxUnavailableError),
        (409, "conflict", MailboxRefusedError),
    ],
)
async def test_any_other_answer_says_nothing_of_the_account(
    fake_service: FakeService, mailbox: Mailbox, status: int, code: str, kind: type
) -> None:
    fake_service.instead = lambda _: _answers(status, code)
    with pytest.raises(kind) as raised:
        await mailbox.message(REF)
    assert not isinstance(raised.value, AccountUnavailableError)


async def test_the_accounts_granted_are_believed_for_a_while(
    fake_service: FakeService, mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cockpit keeps one mailbox and no pass asks anew: an account
    granted since is found, and its message gone is a message gone."""
    now = [1000.0]
    monkeypatch.setattr(asking.time, "monotonic", lambda: now[0])
    new = MessageRef(account_id="acc9", message_id="m1")
    for _ in range(2):
        with pytest.raises(AccountUnavailableError, match="not granted"):
            await mailbox.headline(new)
    asked = [r for r in fake_service.requests if r.url.path == "/v1/me"]
    assert len(asked) == 1

    fake_service.folders["acc9"] = list(fake_service.folders[ACCOUNT])
    now[0] += 61
    with pytest.raises(MessageGoneError):
        await mailbox.headline(new)


async def test_an_account_is_asked_for_something_its_provider_answers(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    fake_service.add(wire_message("m1"))
    fake_service.requests.clear()
    await mailbox.reaches(ACCOUNT)
    [asked] = fake_service.requests
    assert asked.url.path == f"/v1/accounts/{ACCOUNT}/messages"
    assert asked.url.params["limit"] == "1"
