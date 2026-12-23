"""A draft two sends want at once, and one changed between its send and
its copy: what goes out goes out once, and the sent folder holds what
went out."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from datetime import timedelta
from email import message_from_bytes
from typing import Any

import pytest

from benethos_mailbox_service.data.models import (
    DraftMessage,
    Message,
    OutboxJob,
    OutgoingMessage,
    ProviderType,
    Recipient,
    SendResult,
    SentMessage,
)
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.domain.rights import permissions
from benethos_mailbox_service.errors import (
    ConflictError,
    MailboxServiceError,
    NotSupportedError,
    OutcomeUnknownError,
    ProviderUnavailableError,
)

from .... import conformance_helpers
from ....conftest import ADMIN, create_account
from .outbox_helpers import Outbox, build

# A draft of another mail client, without a Message-ID.
UNNAMED = b"To: bob@example.com\r\nSubject: Hi\r\n\r\nHi.\r\n"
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


def _losing_the_answer(box: Outbox, *, went_out: bool) -> None:
    """The answer to the next send is lost, after the server took the mail
    or before."""
    provider = box.memory()
    real = provider.send

    async def lost(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        provider.send = real  # type: ignore[method-assign]
        if went_out:
            await real(raw, sender, recipients)
        raise OutcomeUnknownError("lost")

    provider.send = lost  # type: ignore[method-assign]


def _sending(box: Outbox, draft_id: str) -> Awaitable[SendResult]:
    outgoing = box.services.mailbox.outgoing
    return outgoing.send_draft(box.access, box.account_id, draft_id)


async def _draft(box: Outbox) -> str:
    outgoing = box.services.mailbox.outgoing
    return (await outgoing.create_draft(box.access, box.account_id, DRAFT)).id


def _waiting(box: Outbox, raw: bytes | None) -> OutboxJob:
    """A draft put into the outbox for a minute from now: ``raw`` as
    another mail client stored it, else one the service made."""
    outgoing = box.services.mailbox.outgoing

    async def queued() -> OutboxJob:
        if raw is None:
            draft_id = await _draft(box)
        else:
            draft_id = (await box.memory().save_draft(raw, None)).id
        send_at = box.clock.now + timedelta(minutes=1)
        return await outgoing.queue_draft(box.access, box.account_id, draft_id, send_at)

    return asyncio.run(queued())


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

    ended = box.job(asyncio.run(now()))
    assert (ended.state, ended.last_error) == ("cancelled", "sent_directly")
    box.round()
    assert box.job(ended.id) == ended
    assert len(box.sent()) == 1
    assert box.outcomes().count(("cancelled", "sent_directly")) == 1


def test_a_draft_that_may_be_out_is_not_sent_by_hand(box: Outbox) -> None:
    job = box.queue()
    box.failing(OutcomeUnknownError("lost"))
    box.round()
    assert box.job(job.id).unclear_since is not None
    with pytest.raises(ConflictError):
        asyncio.run(_sending(box, job.draft_id))


@pytest.mark.parametrize("went_out", [True, False])
def test_a_draft_that_waits_and_may_be_out_is_looked_for_first(
    box: Outbox, went_out: bool
) -> None:
    """Sent by hand, and the server's answer lost: its job does not send
    it once more."""
    job = box.queue(minutes=1)
    _losing_the_answer(box, went_out=went_out)
    with pytest.raises(OutcomeUnknownError):
        asyncio.run(_sending(box, job.draft_id))
    before = len(box.sent())
    box.clock.tick(seconds=61)
    box.round()
    waits = box.job(job.id)
    assert (waits.state, len(box.sent())) == ("queued", before)
    assert waits.unclear_since is not None
    box.clock.tick(seconds=900)
    box.round()
    # In the sent folder it is told as sent, else it goes out now.
    assert box.job(job.id).state == "sent"
    assert len(box.sent()) == 1


def test_a_draft_without_an_id_goes_out_under_the_one_its_job_looks_for(
    box: Outbox,
) -> None:
    """A draft another mail client made may carry no Message-ID. Sent by
    hand while it waits, it gets the job's, by which the job finds it."""
    job = _waiting(box, UNNAMED)
    _losing_the_answer(box, went_out=True)
    with pytest.raises(OutcomeUnknownError):
        asyncio.run(_sending(box, job.draft_id))
    for seconds in (61, 900):
        box.clock.tick(seconds=seconds)
        box.round()
    assert box.job(job.id).state == "sent"
    [raw] = box.sent()
    assert message_from_bytes(raw)["Message-ID"] == job.message_id_header


@pytest.mark.parametrize("through_the_outbox", [False, True])
def test_a_draft_being_sent_is_neither_replaced_nor_deleted(
    box: Outbox, through_the_outbox: bool
) -> None:
    provider = box.memory()
    outgoing = box.services.mailbox.outgoing
    real = provider.send
    other = DraftMessage(to=[Recipient(email="eve@example.com")], text="Other.")

    async def meanwhile(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        with pytest.raises(ConflictError):
            await outgoing.update_draft(ADMIN, box.account_id, draft_id, other)
        with pytest.raises(ConflictError):
            await outgoing.delete_draft(ADMIN, box.account_id, draft_id)
        return await real(raw, sender, recipients)

    provider.send = meanwhile  # type: ignore[method-assign]
    if through_the_outbox:
        draft_id = box.queue().draft_id
        box.round()
    else:
        draft_id = asyncio.run(_draft(box))
        asyncio.run(_sending(box, draft_id))
    assert len(box.sent()) == 1 and box.drafts() == []


def test_on_imap_a_new_version_does_not_go_with_the_one_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The id of a draft there follows its new version, so the send would
    delete that one."""
    found = conformance_helpers.box("imap")
    services, account_id = conformance_helpers.services_of(found, monkeypatch)
    outgoing = services.mailbox.outgoing
    real = ImapProvider.send
    other = DraftMessage(to=[Recipient(email="eve@example.com")], text="Other.")

    async def send(
        self: ImapProvider, raw: bytes, sender: str, recipients: list[str]
    ) -> SentMessage:
        with pytest.raises(ConflictError):
            await outgoing.update_draft(ADMIN, account_id, draft_id, other)
        return await real(self, raw, sender, recipients)

    monkeypatch.setattr(ImapProvider, "send", send)
    draft_id = asyncio.run(outgoing.create_draft(ADMIN, account_id, DRAFT)).id
    asyncio.run(outgoing.send_draft(ADMIN, account_id, draft_id))
    assert found.smtp is not None and len(found.smtp.sent) == 1


# A draft the service made, and one of another mail client.
BOTH = pytest.mark.parametrize("raw", [None, UNNAMED], ids=["ours", "unnamed"])


def _rounds(box: Outbox) -> None:
    """The job's time comes, then the time an unclear one waits."""
    for seconds in (61, 900):
        box.clock.tick(seconds=seconds)
        box.round()


@BOTH
@pytest.mark.parametrize(
    "refusal", [ProviderUnavailableError("away"), NotSupportedError("no UIDPLUS")]
)
def test_a_draft_that_outlives_its_direct_send_goes_out_once(
    box: Outbox, raw: bytes | None, refusal: MailboxServiceError
) -> None:
    """The draft cannot be deleted, once or never: its job is ended by the
    send, not by the draft that is gone."""
    job = _waiting(box, raw)

    async def refused(draft_id: str) -> None:
        raise refusal

    box.memory().delete_draft = refused  # type: ignore[method-assign]
    asyncio.run(_sending(box, job.draft_id))
    assert box.job(job.id).state == "cancelled"
    assert box.drafts() == [job.draft_id]
    _rounds(box)
    assert box.job(job.id).state == "cancelled" and len(box.sent()) == 1


@BOTH
def test_a_direct_send_cut_off_is_looked_for_first(
    box: Outbox, raw: bytes | None
) -> None:
    """The service stops after the server took the mail and before it says
    so: the job was marked before the server was asked."""
    job = _waiting(box, raw)
    provider = box.memory()
    real = provider.send

    async def cut_off(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        provider.send = real  # type: ignore[method-assign]
        await real(raw, sender, recipients)
        raise asyncio.CancelledError

    provider.send = cut_off  # type: ignore[method-assign]
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(_sending(box, job.draft_id))
    assert box.job(job.id).unclear_since is not None
    _rounds(box)
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1


@BOTH
def test_a_job_due_during_a_direct_send_waits_for_its_outcome(
    box: Outbox, raw: bytes | None
) -> None:
    """Its time comes while the server has the mail, and the answer is
    lost: the round leaves the job alone, the next one looks first."""
    job = _waiting(box, raw)
    provider = box.memory()
    real = provider.send

    async def lost(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        provider.send = real  # type: ignore[method-assign]
        await real(raw, sender, recipients)
        box.clock.tick(seconds=3600)
        await box.runner.send_due()
        assert box.job(job.id).state == "queued"
        raise OutcomeUnknownError("lost")

    provider.send = lost  # type: ignore[method-assign]
    with pytest.raises(OutcomeUnknownError):
        asyncio.run(_sending(box, job.draft_id))
    _rounds(box)
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1


def test_a_round_reads_a_job_as_it_stands_once_it_has_the_draft(box: Outbox) -> None:
    """A direct send ends unclear between the round's list and the job's
    turn: the round does not go by what it read before."""
    other = create_account(
        box.services.accounts, ProviderType.MEMORY, "two@example.com"
    ).id
    before = box.queue(account_id=other)
    box.clock.tick(seconds=1)
    job = box.queue()
    _losing_the_answer(box, went_out=True)
    first = box.memory(other)
    real = first.send

    async def meanwhile(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        with pytest.raises(OutcomeUnknownError):
            await _sending(box, job.draft_id)
        return await real(raw, sender, recipients)

    first.send = meanwhile  # type: ignore[method-assign]
    box.round()
    assert box.job(before.id).state == "sent"
    assert box.job(job.id).unclear_since is not None
    _rounds(box)
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1


def test_a_direct_send_that_failed_leaves_the_job_as_it_was(box: Outbox) -> None:
    job = _waiting(box, None)
    box.failing(ProviderUnavailableError("away"))
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(_sending(box, job.draft_id))
    assert box.job(job.id) == job
    box.clock.tick(seconds=61)
    box.round()
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1


def test_a_job_cancelled_during_the_direct_send_stays_ended(box: Outbox) -> None:
    job = _waiting(box, None)
    outgoing = box.services.mailbox.outgoing
    provider = box.memory()
    real = provider.get_draft

    async def meanwhile(draft_id: str) -> bytes:
        provider.get_draft = real  # type: ignore[method-assign]
        outgoing.jobs.cancel_send(box.access, box.account_id, job.id)
        return await real(draft_id)

    provider.get_draft = meanwhile  # type: ignore[method-assign]
    asyncio.run(_sending(box, job.draft_id))
    ended = box.job(job.id)
    assert (ended.state, ended.last_error) == ("cancelled", "cancelled_by_user")
    assert len(box.sent()) == 1


def test_a_draft_of_a_server_without_uidplus_goes_out_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Such a server deletes no draft for good, with nothing failing."""
    found = conformance_helpers.box("imap")
    found.fake.announced.remove("UIDPLUS")
    services, account_id = conformance_helpers.services_of(found, monkeypatch)
    user = services.users.create_user(
        ADMIN, "sender", [], [], service=[permissions.ADMIN]
    )
    access = services.auth.access_of(user.id)
    assert access is not None and services.outbox is not None
    runner, outgoing = services.outbox, services.mailbox.outgoing

    async def queued_then_sent() -> OutboxJob:
        draft = await outgoing.create_draft(access, account_id, DRAFT)
        job = await outgoing.queue_draft(access, account_id, draft.id)
        await outgoing.send_draft(access, account_id, draft.id)
        await runner.send_due()
        return job

    job = asyncio.run(queued_then_sent())
    assert found.smtp is not None and len(found.smtp.sent) == 1
    assert outgoing.outbox.jobs.get(job.id).state == "cancelled"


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


def test_a_copy_owed_ends_with_its_draft(box: Outbox) -> None:
    """Its owner tidied the drafts folder after the send."""
    provider = box.memory()

    async def send(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        provider.outbox.append((sender, recipients, raw))
        return SentMessage(copy_error="the sent folder refused")

    provider.send = send  # type: ignore[method-assign]
    job = box.queue()
    box.round()
    assert box.job(job.id).state == "copying"
    outgoing = box.services.mailbox.outgoing
    asyncio.run(outgoing.delete_draft(ADMIN, box.account_id, job.draft_id))
    box.clock.tick(seconds=60)
    box.round()
    ended = box.job(job.id)
    assert (ended.state, ended.last_error) == ("sent", "no_sent_copy")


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
