"""The repository of the Idempotency-Key: a result kept per account,
user and key, purged by age, forgotten with its account, and the key of
a direct send that points at its record. One contract, the same tests
for every store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from benethos_mailbox_service.data.models import Account, ProviderType
from benethos_mailbox_service.data.storage import (
    IdempotencyRepository,
    Repositories,
    StoredResult,
)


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
