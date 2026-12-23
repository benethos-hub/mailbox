"""A pass reads the folders one after another. A message another client
moves meanwhile shows as gone from one and is in none read before: it is
not told as deleted, and keeps its id. And a message is new by its time
of arrival, stamped by another clock than ours."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.providers import Reads
from benethos_mailbox_service.data.providers.base import (
    ChangedMessage,
    FolderChanges,
)
from benethos_mailbox_service.data.providers.gmail import reading
from benethos_mailbox_service.data.providers.imap import mappers
from benethos_mailbox_service.domain.sync.passes import DeltaPass, DeltaState

from ...clocks import Clock
from ...conftest import CHEAP, create_account
from ...data.providers import gmail_adapter, microsoft_adapter
from ...gmail_fake import FakeGmail
from ...graph_fake import FakeGraph
from ...imap_fake import FakeMailBox, make_message
from ..sync_helpers import ids_by_subject, recorded


def _world(make: Callable[[], Reads]) -> tuple[Services, str, Clock]:
    clock = Clock()
    services = build_services(
        Settings(storage="memory"),
        provider_factory=lambda kind, settings, credentials: make(),
        password_hasher=CHEAP,
        clock=clock,
    )
    account = create_account(services.accounts, ProviderType.MEMORY, "me@example.org")
    return services, account.id, clock


class _Interrupted:
    """A fake server at which another client acts once, right after the
    answer to the first request ``when`` picks."""

    when: Callable[[httpx.Request], bool] | None = None
    act: Callable[[], Any]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        answer: httpx.Response = super().__call__(request)  # type: ignore[misc]
        if self.when is not None and self.when(request):
            self.when = None
            self.act()
        return answer


class Graph(_Interrupted, FakeGraph):
    pass


class Gmail(_Interrupted, FakeGmail):
    pass


async def test_graph_a_mail_moved_into_a_folder_read_before_is_changed() -> None:
    graph = Graph()
    services, account, clock = await asyncio.to_thread(
        _world, lambda: microsoft_adapter.adapter(graph)
    )
    moved = graph.add_message("junkemail", createdDateTime="2026-09-20T10:00:00Z")
    gone = graph.add_message("junkemail", createdDateTime="2026-09-20T10:00:00Z")
    await services.sync.sync_account(account)
    inbox = graph.well_known["inbox"]
    graph.when = lambda r: inbox in r.url.path and "delta" in r.url.path
    graph.act = lambda: graph.other_client_changes(moved, parentFolderId=inbox)
    del graph.messages[gone]
    clock.tick(minutes=5)
    await services.sync.sync_account(account)
    told = [(kind, message) for kind, message, _ in recorded(services, account)]
    assert ("message.updated", moved) in told
    assert ("message.deleted", moved) not in told
    before = len(told)
    clock.tick(minutes=5)
    await services.sync.sync_account(account)
    assert len(recorded(services, account)) == before


async def test_gmail_a_mail_archived_during_the_pass_is_changed() -> None:
    gmail = Gmail()
    archived = gmail.add_message(labels=["INBOX"])
    services, account, clock = await asyncio.to_thread(
        _world, lambda: gmail_adapter.adapter(gmail)
    )
    await services.sync.sync_account(account)
    # All Mail is read first, every label after it.
    gmail.when = lambda r: r.url.path.endswith("/history")
    gmail.act = lambda: gmail._modify(archived, [], ["INBOX"])
    clock.tick(minutes=5)
    await services.sync.sync_account(account)
    told = {(kind, message) for kind, message, _ in recorded(services, account)}
    assert told == {("message.updated", archived)}


async def test_gmail_every_change_between_two_passes_is_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """More than one page of the history holds."""
    monkeypatch.setattr(reading, "PAGE_SIZE", 2)
    gmail = FakeGmail()
    services, account, clock = await asyncio.to_thread(
        _world, lambda: gmail_adapter.adapter(gmail)
    )
    gmail.add_message()
    await services.sync.sync_account(account)
    clock.tick(minutes=2)
    new = [gmail.add_message() for _ in range(5)]
    clock.tick(minutes=3)
    await services.sync.sync_account(account)
    told = [(kind, message) for kind, message, _ in recorded(services, account)]
    assert sorted(told) == [("message.created", message) for message in new]


@pytest.mark.parametrize("change", ["nothing", "read", "label", "moved", "trash"])
async def test_gmail_a_new_mail_is_new_whatever_was_done_to_it(change: str) -> None:
    gmail = Gmail()
    services, account, clock = await asyncio.to_thread(
        _world, lambda: gmail_adapter.adapter(gmail)
    )
    label = gmail.new_label("Work")
    gmail.add_message()
    await services.sync.sync_account(account)
    clock.tick(minutes=2)
    new = gmail.add_message()
    put_on, taken_off = {
        "nothing": ([], []),
        "read": ([], ["UNREAD"]),
        "label": ([label], []),
        "moved": ([label], ["INBOX"]),
        "trash": (["TRASH"], ["INBOX"]),
    }[change]
    gmail._modify(new, put_on, taken_off)
    clock.tick(minutes=3)
    await services.sync.sync_account(account)
    told = [(kind, message) for kind, message, _ in recorded(services, account)]
    assert told == [("message.created", new)]


@pytest.mark.parametrize("deleted", [True, False])
async def test_graph_a_new_mail_read_during_the_pass_is_new(deleted: bool) -> None:
    """A deletion in the pass makes it read the folders twice."""
    graph = Graph()
    services, account, clock = await asyncio.to_thread(
        _world, lambda: microsoft_adapter.adapter(graph)
    )
    old = graph.add_message(createdDateTime="2026-09-20T10:00:00Z")
    await services.sync.sync_account(account)
    clock.now = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
    await services.sync.sync_account(account)
    new = graph.add_message(createdDateTime="2026-09-26T12:01:00Z")
    if deleted:
        del graph.messages[old]
    clock.tick(minutes=5)
    inbox = graph.well_known["inbox"]
    graph.when = lambda r: inbox in r.url.path and "delta" in r.url.path
    graph.act = lambda: graph.other_client_changes(new, isRead=True)
    await services.sync.sync_account(account)
    told = [(kind, message) for kind, message, _ in recorded(services, account)]
    gone = [("message.deleted", old)] if deleted else []
    assert told == [("message.created", new), *gone]


def test_what_a_folder_read_later_says_takes_no_arrival_back() -> None:
    """One names no time, one is read a second time in the pass."""
    began = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
    arrived = began + timedelta(minutes=1)
    now = began + timedelta(minutes=5)
    later = now + timedelta(seconds=1)
    for second in (
        (FolderChanges("2", [ChangedMessage("m", None)], []), DeltaState("1", began)),
        (FolderChanges("2", [ChangedMessage("m", arrived)], []), DeltaState("2", now)),
        (FolderChanges("2", [], ["m"]), DeltaState("1", began)),
    ):
        found = DeltaPass()
        first = FolderChanges("1", [ChangedMessage("m", arrived)], [])
        found.add("inbox", first, DeltaState("0", began), None)
        found.add("label", *second, None)
        assert found.outcome() == (["m"], [], [])
    # An old mail that is moved stays one that changed.
    found = DeltaPass()
    old = ChangedMessage("m", began - timedelta(days=3))
    found.add("inbox", FolderChanges("1", [], ["m"]), DeltaState("0", began), None)
    found.add("label", FolderChanges("1", [old], []), DeltaState("0", later), None)
    assert found.outcome() == ([], ["m"], [])


async def test_imap_a_mail_moved_during_the_pass_keeps_its_id(
    imap_services: Services,
    imap_account_id: str,
    imap_server: FakeMailBox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services, account = imap_services, imap_account_id
    await services.sync.sync_account(account)
    # Both folders change, so the pass reads both, the inbox last.
    imap_server.add("INBOX", 90, make_message("One more"))
    imap_server.add("Archive", 91, make_message("Another"))
    before = (await ids_by_subject(services, account))["Mail 1"]
    adapter = services.adapters.get(account)
    real, reads = adapter.folder_contents, []

    async def contents(folder_id: str) -> list[str]:
        found = await real(folder_id)
        reads.append(folder_id)
        if len(reads) == 1:
            source = "INBOX"
            assert folder_id != mappers.folder_id(source)
            imap_server.other_client_moves(source, 1, "Archive", 95)
        return found

    states = adapter.folder_states

    async def archive_first() -> dict[str, str]:
        found = await states()
        first = mappers.folder_id("Archive")
        return {first: found[first], **found}

    monkeypatch.setattr(adapter, "folder_contents", contents)
    monkeypatch.setattr(adapter, "folder_states", archive_first)
    await services.sync.sync_account(account)
    told = [(kind, message) for kind, message, _ in recorded(services, account)]
    assert ("message.updated", before) in told
    assert not [t for t in told if t[0] == "message.deleted"]
    entry = services.index.get(account, before)
    assert entry is not None and entry.folder_id == mappers.folder_id("Archive")


@pytest.mark.parametrize(
    "arrived",
    [
        "2026-09-26T12:05:05Z",  # the second the last pass began in
        "2026-09-26T12:04:35Z",  # our clock half a minute ahead
        "2026-09-26T12:05:10Z",
    ],
)
async def test_new_mail_is_new_whatever_clock_stamped_it(arrived: str) -> None:
    graph = FakeGraph()
    services, account, clock = await asyncio.to_thread(
        _world, lambda: microsoft_adapter.adapter(graph)
    )
    await services.sync.sync_account(account)
    clock.now = datetime(2026, 9, 26, 12, 5, 5, 500000, tzinfo=UTC)
    await services.sync.sync_account(account)
    message = graph.add_message(createdDateTime=arrived)
    clock.tick(minutes=5)
    await services.sync.sync_account(account)
    told = [(kind, found) for kind, found, _ in recorded(services, account)]
    assert told == [("message.created", message)]


async def test_an_old_mail_that_changes_is_not_new() -> None:
    graph = FakeGraph()
    services, account, clock = await asyncio.to_thread(
        _world, lambda: microsoft_adapter.adapter(graph)
    )
    old = graph.add_message(createdDateTime="2026-09-20T10:00:00Z")
    await services.sync.sync_account(account)
    clock.now = datetime(2026, 9, 26, 12, 5, 5, tzinfo=UTC)
    await services.sync.sync_account(account)
    graph.other_client_changes(old, isRead=True)
    clock.tick(minutes=5)
    await services.sync.sync_account(account)
    told = [(kind, found) for kind, found, _ in recorded(services, account)]
    assert told == [("message.updated", old)]
