"""Idempotency-Key on sending (CONCEPT 6.4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import anyio
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    Account,
    Grant,
    ProviderType,
    SendResult,
)
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.data.storage import (
    IdempotencyRepository,
    InMemoryIdempotencyRepository,
    InMemorySendLogRepository,
    Repositories,
    StoredResult,
)
from benethos_mailbox_service.domain.mailbox import Idempotency
from benethos_mailbox_service.errors import (
    IdempotencyConflictError,
    OutcomeUnknownError,
    ProviderError,
    StorageError,
)

from ....clocks import Clock
from ....conftest import bearer_for

BODY = {"to": [{"email": "you@example.com"}], "subject": "Once", "text": "Hallo"}


def outbox(services: Services, account_id: str) -> list[object]:
    provider = services.adapters.get(account_id)
    assert isinstance(provider, MemoryProvider)
    return list(provider.outbox)


# --- through the API ------------------------------------------------------


def test_a_retry_returns_the_first_result(
    client: TestClient, services: Services, account_id: str
) -> None:
    url = f"/v1/accounts/{account_id}/send"
    first = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    again = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    assert len(outbox(services, account_id)) == 1


def test_the_same_key_with_another_message(
    client: TestClient, services: Services, account_id: str
) -> None:
    url = f"/v1/accounts/{account_id}/send"
    client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    other = client.post(
        url, json={**BODY, "subject": "Other"}, headers={"Idempotency-Key": "k1"}
    )
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "idempotency_conflict"
    assert len(outbox(services, account_id)) == 1


def test_a_corrected_message_after_a_refusal_is_sent(
    client: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = services.adapters.get(account_id)
    assert isinstance(provider, MemoryProvider)
    real = provider.send

    async def refuses(raw: bytes, sender: str, recipients: list[str]) -> object:
        raise ProviderError("the server said no")

    monkeypatch.setattr(provider, "send", refuses)
    url = f"/v1/accounts/{account_id}/send"
    first = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    monkeypatch.setattr(provider, "send", real)
    corrected = client.post(
        url, json={**BODY, "subject": "Corrected"}, headers={"Idempotency-Key": "k1"}
    )
    assert (first.status_code, corrected.status_code) == (502, 200)
    assert len(outbox(services, account_id)) == 1


def test_a_key_is_the_callers_own(
    client: TestClient, services: Services, account_id: str
) -> None:
    # Two users send the same request with the same key, e.g. two MCP
    # clients: each sends once, and each retry gets its own result.
    url = f"/v1/accounts/{account_id}/send"
    grant = Grant(accounts=[account_id], allow=["send"])
    users = [bearer_for(services, grant), bearer_for(services, grant)]
    answers = [
        client.post(url, json=BODY, headers={"Idempotency-Key": "k1", **user})
        for user in users + users
    ]
    assert [a.status_code for a in answers] == [200] * 4
    first, other, first_again, other_again = (a.json() for a in answers)
    assert first != other
    assert (first_again, other_again) == (first, other)
    assert len(outbox(services, account_id)) == 2


def test_a_retry_after_failed_bookkeeping_does_not_send_again(
    client: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object) -> None:
        raise StorageError("the database is locked")

    # The provider accepted the mail: the change log after it fails.
    monkeypatch.setattr(services.sync, "changed", broken)
    url = f"/v1/accounts/{account_id}/send"
    first = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    again = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    assert len(outbox(services, account_id)) == 1


def test_a_retry_after_an_unknown_outcome_sends_nothing(
    client: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = services.adapters.get(account_id)
    assert isinstance(provider, MemoryProvider)
    real = provider.send

    async def unclear(raw: bytes, sender: str, recipients: list[str]) -> object:
        await real(raw, sender, recipients)
        raise OutcomeUnknownError("the connection broke")

    monkeypatch.setattr(provider, "send", unclear)
    url = f"/v1/accounts/{account_id}/send"
    first = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    monkeypatch.setattr(provider, "send", real)
    again = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    assert first.status_code == again.status_code == 502
    assert "not sent again" in again.json()["error"]["message"]
    assert len(outbox(services, account_id)) == 1
    # A new key sends it, knowingly.
    other = client.post(url, json=BODY, headers={"Idempotency-Key": "k2"})
    assert other.status_code == 200
    assert len(outbox(services, account_id)) == 2


def test_a_retry_whose_result_was_not_kept_answers_from_the_audit(
    client: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = services.repositories.idempotency
    real = store.put

    def pointer_only(account: str, user: str, key: str, stored: StoredResult) -> None:
        if stored.result is not None:
            raise StorageError("the disk is full")
        real(account, user, key, stored)

    monkeypatch.setattr(store, "put", pointer_only)
    url = f"/v1/accounts/{account_id}/send"
    first = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    again = client.post(url, json=BODY, headers={"Idempotency-Key": "k1"})
    assert first.status_code == again.status_code == 200
    assert again.json()["message_id_header"] == first.json()["message_id_header"]
    assert again.json()["sent_copy_id"] is None
    assert len(outbox(services, account_id)) == 1


def test_a_retry_of_a_draft_after_an_unknown_outcome_sends_nothing(
    client: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drafts = f"/v1/accounts/{account_id}/drafts"
    draft = client.post(drafts, json=BODY).json()
    provider = services.adapters.get(account_id)
    assert isinstance(provider, MemoryProvider)

    async def unclear(raw: bytes, sender: str, recipients: list[str]) -> object:
        raise OutcomeUnknownError("the connection broke")

    monkeypatch.setattr(provider, "send", unclear)
    url = f"{drafts}/{draft['id']}/send"
    first = client.post(url, headers={"Idempotency-Key": "k1"})
    calls: list[bool] = []

    async def counted(raw: bytes, sender: str, recipients: list[str]) -> object:
        calls.append(True)
        raise AssertionError("sent again")

    monkeypatch.setattr(provider, "send", counted)
    again = client.post(url, headers={"Idempotency-Key": "k1"})
    assert first.status_code == again.status_code == 502
    assert calls == []


def test_without_a_key_every_request_sends(
    client: TestClient, services: Services, account_id: str
) -> None:
    url = f"/v1/accounts/{account_id}/send"
    client.post(url, json=BODY)
    client.post(url, json=BODY)
    assert len(outbox(services, account_id)) == 2


def test_an_empty_key_is_refused(client: TestClient, account_id: str) -> None:
    answer = client.post(
        f"/v1/accounts/{account_id}/send", json=BODY, headers={"Idempotency-Key": ""}
    )
    assert answer.status_code == 422


# --- the rules ------------------------------------------------------------


RESULT = SendResult(message_id_header="<1@example.com>")


async def test_a_key_counts_for_24_hours() -> None:
    clock = Clock(datetime(2026, 9, 24, 12, 0, tzinfo=UTC))
    idempotency = Idempotency(
        InMemoryIdempotencyRepository(), InMemorySendLogRepository(), clock
    )
    calls = []

    async def action() -> SendResult:
        calls.append(1)
        return RESULT

    request = SendResult(message_id_header="request")
    await idempotency.run(
        "acc", "k", "send_message", request, action, SendResult, user_id="usr"
    )
    clock.now += timedelta(hours=23)
    await idempotency.run(
        "acc", "k", "send_message", request, action, SendResult, user_id="usr"
    )
    assert len(calls) == 1
    clock.now += timedelta(hours=2)
    await idempotency.run(
        "acc", "k", "send_message", request, action, SendResult, user_id="usr"
    )
    assert len(calls) == 2


async def test_keys_are_per_account_and_operation() -> None:
    idempotency = Idempotency(
        InMemoryIdempotencyRepository(), InMemorySendLogRepository()
    )
    request = SendResult(message_id_header="request")

    async def action() -> SendResult:
        return RESULT

    await idempotency.run(
        "acc_a", "k", "send_message", request, action, SendResult, user_id="usr"
    )
    await idempotency.run(
        "acc_b", "k", "send_message", request, action, SendResult, user_id="usr"
    )
    with pytest.raises(IdempotencyConflictError):
        await idempotency.run(
            "acc_a", "k", "send_draft", request, action, SendResult, user_id="usr"
        )


async def test_a_failure_is_not_stored() -> None:
    idempotency = Idempotency(
        InMemoryIdempotencyRepository(), InMemorySendLogRepository()
    )
    request = SendResult(message_id_header="request")
    attempts = []

    async def flaky() -> SendResult:
        attempts.append(1)
        if len(attempts) == 1:
            raise ProviderError("down")
        return RESULT

    with pytest.raises(ProviderError):
        await idempotency.run(
            "acc", "k", "send_message", request, flaky, SendResult, user_id="usr"
        )
    result = await idempotency.run(
        "acc", "k", "send_message", request, flaky, SendResult, user_id="usr"
    )
    assert result == RESULT


async def test_a_result_that_cannot_be_stored_still_answers() -> None:
    class Full(InMemoryIdempotencyRepository):
        def put(self, *args: object) -> None:
            raise StorageError("the disk is full")

    async def action() -> SendResult:
        return RESULT

    result = await Idempotency(Full(), InMemorySendLogRepository()).run(
        "acc",
        "k",
        "send_message",
        SendResult(message_id_header="request"),
        action,
        SendResult,
        user_id="usr",
    )
    assert result == RESULT


async def test_a_retry_during_the_first_waits_for_it() -> None:
    idempotency = Idempotency(
        InMemoryIdempotencyRepository(), InMemorySendLogRepository()
    )
    request = SendResult(message_id_header="request")
    sends = []

    async def slow() -> SendResult:
        sends.append(1)
        await anyio.sleep(0.05)
        return RESULT

    results: list[SendResult] = []

    async def call() -> None:
        results.append(
            await idempotency.run(
                "acc", "k", "send_message", request, slow, SendResult, user_id="usr"
            )
        )

    async with anyio.create_task_group() as group:
        group.start_soon(call)
        group.start_soon(call)
    assert len(sends) == 1
    assert results == [RESULT, RESULT]


# --- storage --------------------------------------------------------------


@pytest.fixture
def store(repositories: Repositories) -> IdempotencyRepository:
    repositories.accounts.add(
        Account(id="acc", provider=ProviderType.IMAP, email="a@example.com")
    )
    return repositories.idempotency


def test_store_round_trip_and_purge(store: IdempotencyRepository) -> None:
    then = datetime(2026, 9, 24, 12, 0, tzinfo=UTC)
    stored = StoredResult("send_message", "hash", '{"a":1}', then)
    store.put("acc", "usr_a", "k", stored)
    assert store.get("acc", "usr_a", "k") == stored
    assert store.get("acc", "usr_a", "other") is None
    assert store.get("acc", "usr_b", "k") is None
    store.purge(then)
    assert store.get("acc", "usr_a", "k") == stored
    store.purge(then + timedelta(seconds=1))
    assert store.get("acc", "usr_a", "k") is None


def test_store_forgets_an_account(store: IdempotencyRepository) -> None:
    then = datetime(2026, 9, 24, 12, 0, tzinfo=UTC)
    store.put("acc", "usr_a", "k", StoredResult("send_message", "hash", "{}", then))
    store.forget_account("acc")
    assert store.get("acc", "usr_a", "k") is None


def test_store_keeps_a_send_without_a_result(store: IdempotencyRepository) -> None:
    then = datetime(2026, 9, 24, 12, 0, tzinfo=UTC)
    waiting = StoredResult("send_message", "hash", None, then, "snd_1")
    store.put("acc", "usr_a", "k", waiting)
    assert store.get("acc", "usr_a", "k") == waiting
    done = StoredResult("send_message", "hash", "{}", then, "snd_1")
    store.put("acc", "usr_a", "k", done)
    assert store.get("acc", "usr_a", "k") == done
