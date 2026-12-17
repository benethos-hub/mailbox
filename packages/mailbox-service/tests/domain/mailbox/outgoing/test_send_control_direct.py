"""The record of a direct send: written as ``sending`` before the
provider is called, settled after, with the key of the request in one
transaction (CONCEPT 7.7)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from benethos_mailbox_service.data.models import Grant, SendRecord, SentMessage
from benethos_mailbox_service.data.storage import (
    InMemorySendLogRepository,
    Repositories,
)
from benethos_mailbox_service.domain.mailbox import SendControl
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import (
    ProviderError,
    RecipientNotAllowedError,
    SendLimitError,
    StorageError,
)


async def sent() -> SentMessage:
    return SentMessage()


def test_a_send_the_audit_cannot_settle_is_still_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Full(InMemorySendLogRepository):
        def settle(self, record_id: str, **fields: Any) -> bool:
            raise StorageError("the disk is full")

    store = Full()
    access = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"])])
    result = asyncio.run(
        SendControl(store).send(
            access, "send_message", "acc_1", ["a@x.example"], sent, "<m>"
        )
    )
    assert result == asyncio.run(sent())
    assert (
        "u (usr_1) tried to send a message from acc_1, and the audit of sends "
        "does not say how it ended" in caplog.text
    )
    # The record stays in progress, and counts, until the next start.
    [record] = store.list("acc_1", limit=10, before=None)
    assert record.outcome == "sending"


def test_a_send_the_audit_cannot_record_is_not_sent() -> None:
    class Full(InMemorySendLogRepository):
        def add(self, record: SendRecord) -> None:
            raise StorageError("the disk is full")

    called: list[bool] = []

    async def sending() -> SentMessage:
        called.append(True)
        return SentMessage()

    access = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"])])
    with pytest.raises(StorageError):
        asyncio.run(
            SendControl(Full()).send(
                access, "send_message", "acc_1", ["a@x.example"], sending, "<m>"
            )
        )
    assert called == []


def test_a_direct_send_is_on_record_before_it_goes_out(
    repositories: Repositories,
) -> None:
    store = repositories.sends
    control = SendControl(store)
    access = Access(
        "usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"], max_sends_per_day=1)]
    )
    seen: list[tuple[str, str | None]] = []

    async def looking() -> SentMessage:
        [record] = store.list("acc_1", limit=10, before=None)
        seen.append((record.outcome, record.message_id_header))
        return SentMessage(refused=["b@x.example"])

    asyncio.run(
        control.send(access, "send_message", "acc_1", ["a@x.example"], looking, "<m>")
    )
    assert seen == [("sending", "<m>")]
    [record] = store.list("acc_1", limit=10, before=None)
    assert (record.outcome, record.error) == ("sent", None)
    assert (record.refused, record.message_id_header) == (["b@x.example"], "<m>")


def test_a_refused_direct_send_leaves_one_record(repositories: Repositories) -> None:
    store = repositories.sends
    control = SendControl(store)
    access = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"])])

    async def refused() -> SentMessage:
        raise ProviderError("the server said no")

    with pytest.raises(ProviderError):
        asyncio.run(
            control.send(
                access, "send_message", "acc_1", ["a@x.example"], refused, "<m>"
            )
        )
    [record] = store.list("acc_1", limit=10, before=None)
    assert (record.outcome, record.error) == ("failed", "provider_error")


def test_a_fault_of_the_service_leaves_a_direct_send_unknown() -> None:
    store = InMemorySendLogRepository()
    control = SendControl(store)
    access = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"])])

    async def broken() -> SentMessage:
        raise RuntimeError("a fault after the server took it")

    with pytest.raises(RuntimeError):
        asyncio.run(
            control.send(
                access, "send_message", "acc_1", ["a@x.example"], broken, "<m>"
            )
        )
    [record] = store.list("acc_1", limit=10, before=None)
    assert (record.outcome, record.error) == ("unknown", "internal_error")
    # It may have gone out, so it counts.
    assert control.sent_recently("usr_1", "acc_1") == 1


def test_a_send_that_never_comes_back_counts_against_the_limit() -> None:
    store = InMemorySendLogRepository()
    control = SendControl(store)
    access = Access(
        "usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"], max_sends_per_day=1)]
    )

    async def main() -> None:
        hanging = asyncio.Event()

        async def waits() -> SentMessage:
            await hanging.wait()
            return SentMessage()

        task = asyncio.create_task(
            control.send(access, "send_message", "acc_1", ["a@x.example"], waits, "<m>")
        )
        # The send waits for the server now.
        for _ in range(20):
            await asyncio.sleep(0)
        [record] = store.list("acc_1", limit=10, before=None)
        assert record.outcome == "sending"
        assert control.sent_recently("usr_1", "acc_1") == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    # Cancelled while the server may have taken it.
    [record] = store.list("acc_1", limit=10, before=None)
    assert (record.outcome, record.error) == ("unknown", "interrupted")
    with pytest.raises(SendLimitError):
        asyncio.run(
            control.send(access, "send_message", "acc_1", ["a@x.example"], sent, "<n>")
        )


def test_a_cancelled_send_the_audit_cannot_settle_stays_cancelled() -> None:
    class Full(InMemorySendLogRepository):
        def settle(self, record_id: str, **fields: Any) -> bool:
            raise StorageError("the disk is full")

    store = Full()
    control = SendControl(store)
    access = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"])])

    async def main() -> None:
        waiting = asyncio.Event()

        async def waits() -> SentMessage:
            waiting.set()
            await asyncio.Event().wait()
            return SentMessage()

        task = asyncio.create_task(
            control.send(access, "send_message", "acc_1", ["a@x.example"], waits, "<m>")
        )
        await waiting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    # Left for the next start.
    [record] = store.list("acc_1", limit=10, before=None)
    assert record.outcome == "sending"


def test_a_denied_direct_send_leaves_one_record() -> None:
    store = InMemorySendLogRepository()
    access = Access(
        "usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"], recipients=["*@b.x"])]
    )
    with pytest.raises(RecipientNotAllowedError):
        asyncio.run(
            SendControl(store).send(
                access, "send_message", "acc_1", ["a@x.example"], sent, "<m>"
            )
        )
    [record] = store.list("acc_1", limit=10, before=None)
    assert (record.outcome, record.error) == ("denied", "recipient_not_allowed")


def test_a_key_that_cannot_keep_the_record_stops_the_send(
    repositories: Repositories,
) -> None:
    store = repositories.sends
    held = repositories.store
    control = SendControl(
        store, transaction=held.transaction if held is not None else None
    )
    access = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["send"])])
    called: list[bool] = []

    async def sending() -> SentMessage:
        called.append(True)
        return SentMessage()

    def keep(record_id: str) -> None:
        raise StorageError("the disk is full")

    with pytest.raises(StorageError):
        asyncio.run(
            control.send(
                access,
                "send_message",
                "acc_1",
                ["a@x.example"],
                sending,
                "<m>",
                keep=keep,
            )
        )
    assert called == []
    if held is not None:
        # One transaction: the record went with the key.
        assert store.list("acc_1", limit=10, before=None) == []
