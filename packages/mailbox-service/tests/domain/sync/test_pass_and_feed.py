"""A pass of the sync is stored with what it tells of, or not at all: a
database that fails between the two leaves the next pass everything to
find again. On the stores that have a transaction."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TypeVar

import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.models import Abilities, Account, ProviderType
from benethos_mailbox_service.data.protocols.http import ApiClient
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.providers import Reads, Timing
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.data.providers.microsoft import MicrosoftProvider
from benethos_mailbox_service.data.storage import Repositories
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.changes import ChangeFeed
from benethos_mailbox_service.domain.sync.service import SyncService
from benethos_mailbox_service.errors import StorageError

from ...clocks import Clock
from ...conftest import STORES
from ...graph_fake import TOKEN, FakeGraph
from ...imap_fake import FakeMailBox, make_message
from ...oauth_fake import Tokens

T = TypeVar("T")
ACC = "acc_1"


class OneAdapter:
    """What SyncService needs of Adapters, for one account."""

    def __init__(self, provider: Reads) -> None:
        self.provider = provider

    def get(self, account_id: str) -> Reads:
        return self.provider

    def stable_ids(self, account_id: str) -> bool:
        return self.provider.stable_ids

    async def learn(self, account_id: str) -> Abilities:
        return await self.provider.abilities()

    async def call(
        self, account_id: str, operation: Callable[[Reads], Awaitable[T]]
    ) -> T:
        return await operation(self.provider)

    def record(self, account_id: str) -> Account:
        return Account(id=ACC, provider=ProviderType.IMAP, email="me@x.example")


def imap(server: FakeMailBox) -> ImapProvider:
    return ImapProvider(
        {"host": "imap.example.com", "username": "me@x.example"},
        lambda name: SecretStr("secret"),
        session_factory=lambda s: ImapSession(s, client_factory=server),
        timing=Timing(sleep=lambda seconds: None),
    )


def sync_of(
    provider: Reads, stored: Repositories, clock: Clock, days: int = 0
) -> SyncService:
    """The sync of one account on ``stored``, its feed kept ``days``."""
    assert stored.store is not None
    adapters: Any = OneAdapter(provider)
    stored.accounts.add(adapters.record(ACC))
    return SyncService(
        adapters,
        stored.index,
        feed=ChangeFeed(stored.changes, days=days, clock=clock),
        clock=clock,
        activity=ActivityLog(clock, transaction=stored.store.transaction),
    )


def told(sync: SyncService) -> list[str]:
    return [e.record.type for e in sync.feed.after([ACC], 0, limit=100)]


def fails_once(
    monkeypatch: pytest.MonkeyPatch, stored: Repositories, name: str
) -> None:
    """The next ``name`` of the feed's store fails, as a full disk does."""
    whole = getattr(stored.changes, name)

    def failing(*args: Any, **kwargs: Any) -> Any:
        monkeypatch.setattr(stored.changes, name, whole)
        raise StorageError("database or disk is full")

    monkeypatch.setattr(stored.changes, name, failing)


on_a_database = pytest.mark.parametrize(
    "repositories", [s for s in STORES if s != "memory"], indirect=True
)


@on_a_database
async def test_a_pass_the_feed_failed_in_is_found_again(
    repositories: Repositories,
    imap_server: FakeMailBox,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync = sync_of(imap(imap_server), repositories, clock)
    await sync.sync_account(ACC)
    states = repositories.index.folder_states(ACC)
    when = datetime(2026, 9, 20, tzinfo=UTC)
    imap_server.add("INBOX", 9, make_message("New", date=when))
    fails_once(monkeypatch, repositories, "append")
    with pytest.raises(StorageError):
        await sync.sync_account(ACC)
    assert repositories.index.folder_states(ACC) == states
    assert told(sync) == []
    await sync.sync_account(ACC)
    assert told(sync) == ["message.created"]


@on_a_database
async def test_a_delta_pass_the_feed_failed_in_keeps_the_old_tokens(
    repositories: Repositories, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph = FakeGraph()
    clock_of: Any = graph
    clock_of.clock = "2026-09-26T09:00:00Z"
    [old, gone] = [graph.add_message(subject=s) for s in ("Old", "Gone")]
    provider = MicrosoftProvider(
        Tokens(TOKEN), ApiClient(transport=httpx.MockTransport(graph))
    )
    sync = sync_of(provider, repositories, clock)
    await sync.sync_account(ACC)
    states = repositories.index.folder_states(ACC)
    clock.tick(minutes=5)
    clock_of.clock = clock.now.strftime("%Y-%m-%dT%H:%M:%SZ")
    graph.add_message(subject="New")
    graph.other_client_changes(old, isRead=True)
    del graph.messages[gone]
    fails_once(monkeypatch, repositories, "append")
    with pytest.raises(StorageError):
        await sync.sync_account(ACC)
    assert repositories.index.folder_states(ACC) == states
    assert told(sync) == []
    await sync.sync_account(ACC)
    assert told(sync) == ["message.created", "message.updated", "message.deleted"]


@on_a_database
async def test_a_purge_of_the_feed_that_fails_undoes_no_pass(
    repositories: Repositories,
    imap_server: FakeMailBox,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync = sync_of(imap(imap_server), repositories, clock, days=30)
    await sync.sync_account(ACC)
    clock.tick(hours=2)
    when = datetime(2026, 9, 20, tzinfo=UTC)
    imap_server.add("INBOX", 9, make_message("New", date=when))
    fails_once(monkeypatch, repositories, "purge")
    with pytest.raises(StorageError):
        await sync.sync_account(ACC)
    assert told(sync) == ["message.created"]
