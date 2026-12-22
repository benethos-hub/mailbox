from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import (
    Folder,
    FolderRole,
    Grant,
    Message,
    MessageSummary,
    Page,
    ProviderType,
)
from benethos_mailbox_service.data.providers import CredentialReader, ProviderSettings
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.domain.mailbox.across import PAGES
from benethos_mailbox_service.domain.mailbox.merge import newest_first
from benethos_mailbox_service.errors import ProviderUnavailableError

from ...conftest import admin_bearer, bearer_for, create_account

START = datetime(2026, 9, 1, tzinfo=UTC)
INBOX = Folder(id="inbox", name="Inbox", role=FolderRole.INBOX)
# Every folder but the trash and junk: the list across all of them.
ALL = Folder(id="all", name="All Mail", role=FolderRole.ALL)


class Flaky(MemoryProvider):
    fail = False

    async def list_messages(self, *args: Any, **kwargs: Any) -> Page[MessageSummary]:
        if self.fail:
            raise ProviderUnavailableError("the mail server is not reachable")
        return await super().list_messages(*args, **kwargs)


# The services, a client of the API, the three accounts and their adapters.
World = tuple[Services, TestClient, list[str], list[Flaky]]


def _messages(prefix: str, hours: list[int], folder: str = "inbox") -> list[Message]:
    return [
        Message(
            id=f"{prefix}{h}",
            folder_ids=[folder],
            subject=f"{prefix}{h}",
            date=START + timedelta(hours=h),
        )
        for h in hours
    ]


def test_the_newest_by_when_it_was_received() -> None:
    late = MessageSummary(id="x", date=START, received=START + timedelta(hours=5))
    early = MessageSummary(id="y", date=START + timedelta(hours=3))
    undated = MessageSummary(id="z")
    assert sorted([undated, early, late], key=newest_first) == [late, early, undated]


@pytest.fixture
def world() -> World:
    adapters = [
        Flaky(folders=[INBOX, ALL], messages=_messages("a", [9, 7, 5, 3, 1])),
        Flaky(folders=[INBOX, ALL], messages=_messages("b", [10, 8, 2])),
        Flaky(
            folders=[
                Folder(id="archive", name="Archive", role=FolderRole.ARCHIVE),
                ALL,
            ],
            messages=_messages("c", [6, 4], folder="archive"),
        ),
    ]
    by_name = dict(zip("abc", adapters, strict=True))

    def factory(
        kind: ProviderType, settings: ProviderSettings, credentials: CredentialReader
    ) -> Flaky:
        return by_name[str(settings["name"])]

    settings = Settings(storage="memory")
    services = build_services(settings, provider_factory=factory)
    ids = [
        create_account(
            services.accounts,
            ProviderType.MEMORY,
            f"{n}@example.com",
            settings={"name": n},
        ).id
        for n in "abc"
    ]
    client = TestClient(create_app(settings, services), headers=admin_bearer(services))
    return services, client, ids, adapters


def _walk(client: TestClient, limit: int, **params: object) -> list[list[str]]:
    pages = []
    cursor = None
    while True:
        query = {"limit": limit, **params, **({"cursor": cursor} if cursor else {})}
        body = client.get("/v1/messages", params=query).json()
        pages.append([m["subject"] for m in body["items"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


def test_every_message_once_newest_first(world: World) -> None:
    _, client, _, _ = world
    pages = _walk(client, limit=3, folder="all")
    flat = [s for page in pages for s in page]
    assert flat == ["b10", "a9", "b8", "a7", "c6", "a5", "c4", "a3", "b2", "a1"]
    assert all(len(page) <= 3 for page in pages)


@pytest.mark.parametrize("limit", [1, 2, 4, 50])
def test_order_holds_for_any_page_size(world: World, limit: int) -> None:
    _, client, _, _ = world
    flat = [s for page in _walk(client, limit=limit, folder="all") for s in page]
    assert flat == ["b10", "a9", "b8", "a7", "c6", "a5", "c4", "a3", "b2", "a1"]


@pytest.mark.parametrize("limit", [1, 2, 3, 4])
def test_an_account_not_listed_by_date_loses_nothing(world: World, limit: int) -> None:
    """IMAP lists by arrival. An old mail filed late comes first there:
    every message still comes once, each page newest first."""
    _, client, _, adapters = world
    adapters[0].messages = _messages("a", [1, 9, 3, 7, 5])
    pages = _walk(client, limit=limit, folder="all")
    every = [s for page in pages for s in page]
    assert sorted(every) == sorted(
        ["a1", "a9", "a3", "a7", "a5", "b10", "b8", "b2", "c6", "c4"]
    )
    for page in pages:
        hours = [int(s[1:]) for s in page]
        assert hours == sorted(hours, reverse=True)


@pytest.mark.parametrize("limits", [[4, 1, 10], [1, 4, 2], [3, 3, 1, 50]])
def test_a_cursor_holds_under_another_limit(world: World, limits: list[int]) -> None:
    """A client may ask each page for another number of messages: every
    message still comes once, in order."""
    _, client, _, _ = world
    seen: list[str] = []
    cursor = None
    for n, limit in enumerate([*limits, *[limits[-1]] * 10]):
        query = {"limit": limit, "folder": "all", **({"cursor": cursor} if n else {})}
        body = client.get("/v1/messages", params=query).json()
        assert len(body["items"]) <= limit
        seen += [m["subject"] for m in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == ["b10", "a9", "b8", "a7", "c6", "a5", "c4", "a3", "b2", "a1"]


def test_without_a_folder_the_inbox(world: World) -> None:
    _, client, ids, _ = world
    body = client.get("/v1/messages", params={"limit": 50}).json()
    assert [m["subject"] for m in body["items"]] == [
        "b10",
        "a9",
        "b8",
        "a7",
        "a5",
        "a3",
        "b2",
        "a1",
    ]
    [lacking] = body["incomplete"]
    assert lacking["account_id"] == ids[2] and lacking["code"] == "not_supported"


def test_items_carry_their_account(world: World) -> None:
    _, client, ids, _ = world
    items = client.get("/v1/messages", params={"limit": 2}).json()["items"]
    assert [i["account_id"] for i in items] == [ids[1], ids[0]]


def test_chosen_accounts_only(world: World) -> None:
    _, client, ids, _ = world
    flat = [
        s
        for page in _walk(client, limit=10, accounts=[ids[2], ids[1]], folder="all")
        for s in page
    ]
    assert flat == ["b10", "b8", "c6", "c4", "b2"]


def test_a_cursor_continues_its_own_search_alone(world: World) -> None:
    _, client, _, _ = world
    first = client.get("/v1/messages", params={"limit": 1, "folder": "inbox"}).json()
    cursor = first["next_cursor"]
    same = client.get(
        "/v1/messages", params={"limit": 1, "folder": "inbox", "cursor": cursor}
    )
    assert same.status_code == 200
    for other in ({"folder": "archive"}, {"folder": "inbox", "q": "a"}):
        answer = client.get("/v1/messages", params={"cursor": cursor, **other})
        assert answer.status_code == 400
        assert "another search" in answer.json()["error"]["message"]


def test_folder_role_per_account(world: World) -> None:
    _, client, ids, _ = world
    archive = _walk(client, limit=10, folder="archive")
    assert archive == [["c6", "c4"]]
    # The accounts without an archive are named, not left out.
    body = client.get("/v1/messages", params={"limit": 10, "folder": "archive"})
    assert body.json()["incomplete"] == [
        {
            "account_id": account_id,
            "code": "not_supported",
            "message": "the account has no archive folder",
        }
        for account_id in ids[:2]
    ]
    inbox = [s for page in _walk(client, limit=10, folder="inbox") for s in page]
    assert "c6" not in inbox
    assert inbox[0] == "b10"


def test_rights_filter_without_a_word(world: World) -> None:
    services, client, ids, _ = world
    headers = bearer_for(services, Grant(accounts=[ids[0]], allow=["mail.read"]))
    body = client.get(
        "/v1/messages",
        params={"accounts": [ids[0], ids[1], "acc_ghost"], "limit": 10},
        headers=headers,
    ).json()
    assert [m["subject"] for m in body["items"]] == ["a9", "a7", "a5", "a3", "a1"]
    assert body["incomplete"] == []


def test_a_failing_account_does_not_keep_the_cursor_alive(world: World) -> None:
    _, client, ids, adapters = world
    adapters[1].fail = True
    # The failed account keeps its place while the others deliver. Once
    # nothing but failed accounts is left, the list ends.
    pages = _walk(client, limit=50, folder="all")
    assert pages == [["a9", "a7", "c6", "a5", "c4", "a3", "a1"], []]


def test_a_failing_account_leaves_the_page_incomplete(world: World) -> None:
    _, client, ids, adapters = world
    adapters[1].fail = True
    body = client.get("/v1/messages", params={"limit": 3, "folder": "all"}).json()
    assert [m["subject"] for m in body["items"]] == ["a9", "a7", "c6"]
    assert body["incomplete"] == [
        {
            "account_id": ids[1],
            "code": "provider_unavailable",
            "message": "the mail server is not reachable",
        }
    ]
    assert client.get(f"/v1/accounts/{ids[1]}").json()["status"] == "unreachable"

    # The failed account keeps its place and joins again later.
    adapters[1].fail = False
    rest = client.get(
        "/v1/messages",
        params={"limit": 50, "folder": "all", "cursor": body["next_cursor"]},
    ).json()
    assert [m["subject"] for m in rest["items"]] == [
        "b10",
        "b8",
        "a5",
        "c4",
        "a3",
        "b2",
        "a1",
    ]


def test_invalid_cursor(world: World) -> None:
    _, client, _, _ = world
    for cursor in ["nonsense", "x_!!!", "x_" + "e30"[:-1]]:
        response = client.get("/v1/messages", params={"cursor": cursor})
        assert response.status_code == 400


def test_per_account_listing_also_names_the_account(world: World) -> None:
    _, client, ids, _ = world
    items = client.get(f"/v1/accounts/{ids[0]}/messages").json()["items"]
    assert {i["account_id"] for i in items} == {ids[0]}
    message = client.get(f"/v1/accounts/{ids[0]}/messages/a9").json()
    assert message["account_id"] == ids[0]


def test_a_grant_reaching_little_reads_on_page_by_page(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An account read for little reads at most ``PAGES`` pages per page of
    the list. The list reads on with the cursor, in the same order."""
    services, client, ids, adapters = world
    small = Folder(id="small", name="Small")
    adapters[0].folders.append(small)
    adapters[0].messages = [
        *_messages("a", list(range(100, 160))),
        *_messages("s", [0], folder="small"),
    ]
    real = adapters[0].list_messages
    asked: list[None] = []

    async def counted(*args: Any, **kwargs: Any) -> Page[MessageSummary]:
        asked.append(None)
        return await real(*args, **kwargs)

    monkeypatch.setattr(adapters[0], "list_messages", counted)
    headers = bearer_for(
        services,
        Grant(accounts=[ids[0]], allow=["mail.read"], folders=["Small"]),
        Grant(accounts=[ids[1]], allow=["mail.read"]),
    )
    pages, cursor = [], None
    while True:
        query = {"folder": "all", "limit": 2, **({"cursor": cursor} if cursor else {})}
        body = client.get("/v1/messages", params=query, headers=headers).json()
        pages.append([m["subject"] for m in body["items"]])
        assert len(asked) <= PAGES * len(pages)
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert pages[0] == []
    assert [s for page in pages for s in page] == ["b10", "b8", "b2", "s0"]


# --- what changes between two pages ------------------------------------------------


@pytest.fixture
def steady(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    """The accounts with pages of their own that hold while mail comes and
    goes, as IMAP's by UID: a cursor names the last message of a page. The
    memory adapter counts."""

    async def list_messages(
        self: Flaky, folder_id: str, *, limit: int, cursor: str | None, search: Any
    ) -> Page[MessageSummary]:
        page = await MemoryProvider.list_messages(
            self, folder_id, limit=200, cursor=None, search=search
        )
        left = [m for m in page.items if cursor is None or _hour(m.id) < int(cursor)]
        shown = left[:limit]
        more = str(_hour(shown[-1].id)) if len(left) > limit else None
        return Page[MessageSummary](items=shown, next_cursor=more)

    monkeypatch.setattr(Flaky, "list_messages", list_messages)
    return world


def _hour(message_id: str) -> int:
    return int(message_id[1:])


def _meanwhile(
    client: TestClient, limit: int, act: Callable[[list[dict[str, Any]]], None]
) -> list[list[str]]:
    """The list page by page, ``act`` called with each page once shown."""
    pages, cursor = [], None
    while True:
        query = {"limit": limit, **({"cursor": cursor} if cursor else {})}
        body = client.get("/v1/messages", params=query).json()
        pages.append([m["subject"] for m in body["items"]])
        act(body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_a_page_put_away_skips_nothing_after_it(steady: World, limit: int) -> None:
    """As an assistant works: list, deal with what is shown, next page."""
    _, client, ids, adapters = steady

    def archive(items: list[dict[str, Any]]) -> None:
        for item in items:
            adapter = adapters[ids.index(item["account_id"])]
            [found] = [m for m in adapter.messages if m.id == item["id"]]
            found.folder_ids = ["elsewhere"]

    pages = _meanwhile(client, limit, archive)
    shown = [name for page in pages for name in page]
    assert shown == ["b10", "a9", "b8", "a7", "a5", "a3", "b2", "a1"]


def test_a_mail_that_arrives_repeats_nothing(steady: World) -> None:
    _, client, _, adapters = steady
    new = _messages("a", [20, 21, 22])

    def arrive(items: list[dict[str, Any]]) -> None:
        if new:
            adapters[0].messages.insert(0, new.pop(0))

    shown = [name for page in _meanwhile(client, 3, arrive) for name in page]
    assert len(shown) == len(set(shown))
    assert {"b10", "a9", "b8", "a7", "a5", "a3", "b2", "a1"} <= set(shown)


@pytest.mark.parametrize("away_on", [0, 1])
def test_an_account_whose_folders_fail_once_joins_again(
    world: World, monkeypatch: pytest.MonkeyPatch, away_on: int
) -> None:
    """On the first page, or on a later one: with a grant that names
    folders each page asks for them. It is named as incomplete and not
    lost for the rest of the list."""
    services, _, ids, adapters = world
    grant = Grant(accounts=["*"], allow=["mail.read"], folders=["inbox"])
    app = create_app(Settings(storage="memory"), services)
    client = TestClient(app, headers=bearer_for(services, grant))
    real, page = adapters[1].list_folders, [0]

    async def folders() -> list[Folder]:
        if page[0] == away_on:
            raise ProviderUnavailableError("away")
        return await real()

    monkeypatch.setattr(adapters[1], "list_folders", folders)
    incomplete: list[list[str]] = []
    cursor, shown = None, []
    while True:
        query = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        body = client.get("/v1/messages", params=query).json()
        shown += [m["subject"] for m in body["items"]]
        incomplete.append([f["account_id"] for f in body["incomplete"]])
        page[0] += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert ids[1] in incomplete[away_on]
    assert sorted(shown) == sorted(["b10", "a9", "b8", "a7", "a5", "a3", "b2", "a1"])
