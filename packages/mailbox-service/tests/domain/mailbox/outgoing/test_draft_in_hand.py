"""A draft two sends want at once, and one changed between its send and
its copy: what goes out goes out once, and the sent folder holds what
went out."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Any

import pytest

from benethos_mailbox_service.data.models import (
    DraftMessage,
    Message,
    OutgoingMessage,
    Recipient,
    SendResult,
    SentMessage,
)
from benethos_mailbox_service.errors import (
    ConflictError,
    OutcomeUnknownError,
    ProviderUnavailableError,
)

from ....conftest import ADMIN
from .outbox_helpers import Outbox, build

DRAFT = DraftMessage(to=[Recipient(email="bob@example.com")], text="Hi.")


@pytest.fixture
def box(messages: list[Message]) -> Outbox:
    return build(messages)


def _slow(box: Outbox) -> None:
    """Each send takes a while, as at a mail server."""
    provider = box.memory()
    real = provider.send

    async def send(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        await asyncio.sleep(0.02)
        return await real(raw, sender, recipients)

    provider.send = send  # type: ignore[method-assign]


def _sending(box: Outbox, draft_id: str) -> Awaitable[SendResult]:
    outgoing = box.services.mailbox.outgoing
    return outgoing.send_draft(box.access, box.account_id, draft_id)


async def _draft(box: Outbox) -> str:
    outgoing = box.services.mailbox.outgoing
    return (await outgoing.create_draft(box.access, box.account_id, DRAFT)).id


def test_a_draft_sent_twice_at_once_goes_out_once(box: Outbox) -> None:
    _slow(box)

    async def both() -> list[Any]:
        draft_id = await _draft(box)
        return await asyncio.gather(
            _sending(box, draft_id), _sending(box, draft_id), return_exceptions=True
        )

    first, second = asyncio.run(both())
    assert isinstance(first, SendResult) and isinstance(second, ConflictError)
    assert len(box.sent()) == 1


def test_a_draft_the_outbox_sends_now_is_not_sent_beside_it(box: Outbox) -> None:
    _slow(box)

    async def both() -> tuple[str, list[Any]]:
        draft_id = await _draft(box)
        job = await box.services.mailbox.outgoing.queue_draft(
            box.access, box.account_id, draft_id
        )

        async def beside() -> SendResult:
            await asyncio.sleep(0.01)
            return await _sending(box, draft_id)

        found = await asyncio.gather(
            box.runner.send_due(), beside(), return_exceptions=True
        )
        return job.id, found

    job_id, (_, refused) = asyncio.run(both())
    assert isinstance(refused, ConflictError)
    assert len(box.sent()) == 1 and box.job(job_id).state == "sent"


def test_a_draft_that_waits_may_be_sent_at_once(box: Outbox) -> None:
    async def now() -> str:
        draft_id = await _draft(box)
        outgoing = box.services.mailbox.outgoing
        job = await outgoing.queue_draft(box.access, box.account_id, draft_id)
        await _sending(box, draft_id)
        return job.id

    job_id = asyncio.run(now())
    box.round()
    assert box.job(job_id).state == "cancelled"
    assert len(box.sent()) == 1


def test_a_draft_that_may_be_out_is_not_sent_by_hand(box: Outbox) -> None:
    job = box.queue()
    box.failing(OutcomeUnknownError("lost"))
    box.round()
    assert box.job(job.id).unclear_since is not None
    with pytest.raises(ConflictError):
        asyncio.run(_sending(box, job.draft_id))


def test_a_failed_send_frees_its_key_for_the_outbox(box: Outbox) -> None:
    outgoing = box.services.mailbox.outgoing
    message = OutgoingMessage(to=[Recipient(email="bob@example.com")], text="Hi.")

    async def send_then_queue() -> None:
        with pytest.raises(ProviderUnavailableError):
            await outgoing.send_message(box.access, box.account_id, message, "key")
        await outgoing.queue_message(box.access, box.account_id, message, None, "key")

    box.failing(ProviderUnavailableError("away"))
    asyncio.run(send_then_queue())
    # A send that may be out holds its key: another request is a conflict.
    message = OutgoingMessage(to=[Recipient(email="eve@example.com")], text="Hi.")

    async def unclear_then_queue() -> None:
        with pytest.raises(OutcomeUnknownError):
            await outgoing.send_message(box.access, box.account_id, message, "other")
        with pytest.raises(ConflictError):
            await outgoing.queue_message(
                box.access, box.account_id, message, None, "other"
            )

    box.failing(OutcomeUnknownError("lost"))
    asyncio.run(unclear_then_queue())


def test_the_copy_of_a_draft_changed_since_is_not_made(box: Outbox) -> None:
    """The sent folder would hold a text and recipients that never went
    out, under the Message-ID of what did."""
    provider = box.memory()

    async def send(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        provider.outbox.append((sender, recipients, raw))
        return SentMessage(copy_error="the sent folder refused")

    provider.send = send  # type: ignore[method-assign]
    job = box.queue()
    box.round()
    assert box.job(job.id).state == "copying"
    other = DraftMessage(to=[Recipient(email="carol@example.com")], text="Other.")
    asyncio.run(
        box.services.mailbox.outgoing.update_draft(
            ADMIN, box.account_id, job.draft_id, other
        )
    )
    box.clock.tick(seconds=60)
    box.round()
    ended = box.job(job.id)
    assert (ended.state, ended.last_error) == ("sent", "no_sent_copy")
    assert box.drafts() == [job.draft_id]
    assert not asyncio.run(provider.find_sent(job.message_id_header))
