"""A draft handed to the outbox through the mailbox service, its job read,
and what the user may do to send: what is sent, and how each refusal is
read."""

from __future__ import annotations

import json

import pytest

from benethos_mailbox_agents.errors import (
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)
from benethos_mailbox_agents.records import MessageRef, SendGrant
from benethos_mailbox_agents.sources.mailbox import Mailbox

from ..agents_fake import ACCOUNT, FakeService, wire_message

REF = MessageRef(account_id=ACCOUNT, message_id="m1")
TO = ("books@example.org",)


async def _draft(fake_service: FakeService, mailbox: Mailbox) -> str:
    fake_service.add(wire_message("m1"))
    return await mailbox.draft_forward(REF, TO, "inline")


def _sends(fake_service: FakeService) -> list[tuple[dict[str, object], str]]:
    return [
        (json.loads(r.content), r.headers.get("Idempotency-Key", ""))
        for r in fake_service.requests
        if r.method == "POST" and r.url.path.endswith("/send")
    ]


async def test_a_draft_goes_to_the_outbox_with_its_key(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    draft = await _draft(fake_service, mailbox)

    job = await mailbox.send_draft(ACCOUNT, draft, "key-1")

    assert _sends(fake_service) == [({"outbox": True}, "key-1")]
    [request] = [r for r in fake_service.requests if r.url.path.endswith("/send")]
    assert request.url.path == f"/v1/accounts/{ACCOUNT}/drafts/{draft}/send"
    assert await mailbox.send_state(ACCOUNT, job) == "queued"


async def test_the_same_key_answers_the_same_job(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    draft = await _draft(fake_service, mailbox)

    first = await mailbox.send_draft(ACCOUNT, draft, "key-1")

    assert await mailbox.send_draft(ACCOUNT, draft, "key-1") == first
    assert len(fake_service.outbox.jobs) == 1


async def test_a_draft_that_waits_with_a_job_is_refused(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    draft = await _draft(fake_service, mailbox)
    await mailbox.send_draft(ACCOUNT, draft, "key-1")

    with pytest.raises(MailboxRefusedError) as found:
        await mailbox.send_draft(ACCOUNT, draft, "key-2")

    assert found.value.status == 409


async def test_a_send_the_grant_does_not_allow_is_refused(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    draft = await _draft(fake_service, mailbox)
    fake_service.write_refusal = (403, "forbidden")

    with pytest.raises(MailboxRefusedError) as found:
        await mailbox.send_draft(ACCOUNT, draft, "key-1")

    assert (found.value.status, found.value.reason) == (403, "forbidden")


async def test_a_draft_that_is_gone_is_a_message_gone(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    fake_service.add(wire_message("m1"))

    with pytest.raises(MessageGoneError):
        await mailbox.send_draft(ACCOUNT, "draft9", "key-1")


async def test_a_service_away_is_away(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    draft = await _draft(fake_service, mailbox)
    fake_service.write_refusal = (502, "provider_unavailable")

    with pytest.raises(MailboxUnavailableError):
        await mailbox.send_draft(ACCOUNT, draft, "key-1")


async def test_a_job_moves_on_and_one_not_known_is_gone(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    draft = await _draft(fake_service, mailbox)
    job = await mailbox.send_draft(ACCOUNT, draft, "key-1")
    fake_service.outbox.jobs[job]["state"] = "sent"

    assert await mailbox.send_state(ACCOUNT, job) == "sent"
    with pytest.raises(MessageGoneError):
        await mailbox.send_state(ACCOUNT, "job99")


async def test_the_rights_to_send_are_read_from_me(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    fake_service.me_accounts[ACCOUNT] = {
        "operations": ["send_draft", "list_outbox"],
        "sending": [
            {"recipients": ["books@example.org"], "max_sends_per_day": 5},
            {"recipients": None, "max_sends_per_day": None},
        ],
        "capabilities": ["drafts", "keywords"],
    }

    found = await mailbox.sending(ACCOUNT)

    assert found.operations == {"send_draft", "list_outbox"}
    assert found.grants == (
        SendGrant(("books@example.org",), 5),
        SendGrant(None, None),
    )
    assert found.capabilities == {"drafts", "keywords"}


async def test_an_account_not_granted_has_no_right_to_send(mailbox: Mailbox) -> None:
    found = await mailbox.sending("acc-other")

    assert (found.operations, found.grants, found.capabilities) == (
        frozenset(),
        (),
        frozenset(),
    )
