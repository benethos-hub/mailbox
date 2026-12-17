"""Idempotency-Key on a direct send (CONCEPT 6.4): the key points at the
record of the send in the audit of sends, and a retry that finds no
result answers from it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import anyio
import pytest

from benethos_mailbox_service.data.models import (
    Grant,
    SendOutcome,
    SendRecord,
    SendResult,
    SentMessage,
)
from benethos_mailbox_service.data.storage import (
    InMemoryIdempotencyRepository,
    InMemorySendLogRepository,
    StoredResult,
)
from benethos_mailbox_service.domain.mailbox import Idempotency, SendControl
from benethos_mailbox_service.domain.mailbox.fingerprint import fingerprint
from benethos_mailbox_service.domain.mailbox.outgoing.sending import Keep
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import (
    IdempotencyConflictError,
    OutcomeUnknownError,
)

from ....clocks import Clock

RESULT = SendResult(message_id_header="<1@example.com>")


def sends_with(outcome: SendOutcome | None) -> InMemorySendLogRepository:
    sends = InMemorySendLogRepository()
    if outcome is not None:
        sends.add(
            SendRecord(
                id="snd_1",
                created_at=datetime(2026, 12, 17, 12, tzinfo=UTC),
                user_id="usr",
                credential_id=None,
                account_id="acc",
                operation="send_message",
                recipients=["b@example.org"],
                outcome=outcome,
                refused=["c@example.org"],
                message_id_header="<1@example.org>",
            )
        )
    return sends


async def first_send(
    idempotency: Idempotency, keeps: str | None, *, user_id: str = "usr"
) -> None:
    """A send under the key that keeps ``keeps`` and then never answers,
    as when the service stops while the server takes it."""

    async def stops(keep: object) -> SendResult:
        if keeps is not None:
            assert callable(keep)
            keep(keeps)
        raise RuntimeError("the service stopped")

    with pytest.raises(RuntimeError):
        await idempotency.send(
            "acc", "k", "send_message", REQUEST, stops, user_id=user_id
        )


REQUEST = SendResult(message_id_header="request")


async def counted_send(
    idempotency: Idempotency, calls: list[int], *, user_id: str = "usr"
) -> SendResult:
    async def action(keep: object) -> SendResult:
        calls.append(1)
        return RESULT

    return await idempotency.send(
        "acc", "k", "send_message", REQUEST, action, user_id=user_id
    )


async def test_a_record_that_says_sent_answers_and_sends_nothing() -> None:
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends_with("sent"))
    await first_send(idempotency, "snd_1")
    calls: list[int] = []
    answer = await counted_send(idempotency, calls)
    assert calls == []
    assert answer == SendResult(
        message_id_header="<1@example.org>", refused=["c@example.org"]
    )


@pytest.mark.parametrize("outcome", ["sending", "unknown"])
async def test_a_record_that_cannot_tell_answers_so_and_sends_nothing(
    outcome: SendOutcome,
) -> None:
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends_with(outcome))
    await first_send(idempotency, "snd_1")
    calls: list[int] = []
    with pytest.raises(OutcomeUnknownError) as unclear:
        await counted_send(idempotency, calls)
    assert calls == []
    # Nothing of the mail in the words.
    assert "example.org" not in unclear.value.message


@pytest.mark.parametrize("outcome", ["failed", "denied", None])
async def test_a_record_of_nothing_sent_runs_the_request_anew(
    outcome: SendOutcome | None,
) -> None:
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends_with(outcome))
    await first_send(idempotency, "snd_1")
    calls: list[int] = []
    assert await counted_send(idempotency, calls) == RESULT
    assert calls == [1]
    # The result is kept now, and answers the next retry.
    assert await counted_send(idempotency, calls) == RESULT
    assert calls == [1]


async def test_a_fault_of_the_service_is_not_sent_again() -> None:
    sends = InMemorySendLogRepository()
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends)
    control = SendControl(sends)
    access = Access("usr", "u", [Grant(accounts=["acc"], allow=["send"])])

    async def broken() -> SentMessage:
        raise RuntimeError("a fault after the server took it")

    async def through_control(keep: Keep | None) -> SendResult:
        await control.send(
            access, "send_message", "acc", ["b@example.org"], broken, "<m>", keep=keep
        )
        return RESULT

    with pytest.raises(RuntimeError):
        await idempotency.send(
            "acc", "k", "send_message", REQUEST, through_control, user_id="usr"
        )
    calls: list[int] = []
    with pytest.raises(OutcomeUnknownError):
        await counted_send(idempotency, calls)
    assert calls == []


async def test_a_record_of_another_users_key_is_not_theirs() -> None:
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends_with("unknown"))
    await first_send(idempotency, "snd_1", user_id="usr_a")
    calls: list[int] = []
    assert await counted_send(idempotency, calls, user_id="usr_b") == RESULT
    assert calls == [1]


async def test_a_key_that_names_another_users_record_runs() -> None:
    keys = InMemoryIdempotencyRepository()
    idempotency = Idempotency(keys, sends_with("sent"))
    # A row no request writes: the key of usr_b names the record of usr.
    keys.put(
        "acc",
        "usr_b",
        "k",
        StoredResult(
            "send_message",
            fingerprint("send_message", REQUEST),
            None,
            datetime.now(UTC),
            send_id="snd_1",
        ),
    )
    calls: list[int] = []
    assert await counted_send(idempotency, calls, user_id="usr_b") == RESULT
    assert calls == [1]


@pytest.mark.parametrize("outcome", ["sent", "sending", "unknown"])
async def test_another_request_under_the_key_is_still_a_conflict(
    outcome: SendOutcome,
) -> None:
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends_with(outcome))
    await first_send(idempotency, "snd_1")

    async def action(keep: object) -> SendResult:
        return RESULT

    with pytest.raises(IdempotencyConflictError):
        await idempotency.send(
            "acc",
            "k",
            "send_message",
            SendResult(message_id_header="other"),
            action,
            user_id="usr",
        )


@pytest.mark.parametrize("outcome", ["failed", "denied", None])
async def test_another_request_after_nothing_was_sent_runs(
    outcome: SendOutcome | None,
) -> None:
    idempotency = Idempotency(InMemoryIdempotencyRepository(), sends_with(outcome))
    await first_send(idempotency, "snd_1")
    calls: list[int] = []

    async def action(keep: object) -> SendResult:
        calls.append(1)
        return RESULT

    other = SendResult(message_id_header="other")
    answer = await idempotency.send(
        "acc", "k", "send_message", other, action, user_id="usr"
    )
    assert (answer, calls) == (RESULT, [1])
    # The key holds the other request now: the first is the conflict.
    with pytest.raises(IdempotencyConflictError):
        await counted_send(idempotency, calls)
    assert calls == [1]


async def test_a_retry_during_the_first_send_waits_for_it() -> None:
    idempotency = Idempotency(
        InMemoryIdempotencyRepository(), InMemorySendLogRepository()
    )
    calls: list[int] = []

    async def slow(keep: Keep | None) -> SendResult:
        calls.append(1)
        assert keep is not None
        keep("snd_x")
        await anyio.sleep(0.05)
        return RESULT

    results: list[SendResult] = []

    async def call() -> None:
        results.append(
            await idempotency.send(
                "acc", "k", "send_message", REQUEST, slow, user_id="usr"
            )
        )

    async with anyio.create_task_group() as group:
        group.start_soon(call)
        group.start_soon(call)
    assert calls == [1]
    assert results == [RESULT, RESULT]


async def test_a_record_kept_for_a_key_goes_after_24_hours() -> None:
    clock = Clock(datetime(2026, 12, 17, 12, 0, tzinfo=UTC))
    idempotency = Idempotency(
        InMemoryIdempotencyRepository(), sends_with("unknown"), clock
    )
    await first_send(idempotency, "snd_1")
    clock.now += timedelta(hours=25)
    calls: list[int] = []
    assert await counted_send(idempotency, calls) == RESULT
    assert calls == [1]
