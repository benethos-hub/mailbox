"""The place of a list across accounts, kept between two of its pages: a
short name for each, for its user alone, for a while."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta

import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import (
    Folder,
    FolderRole,
    Grant,
    Message,
    MessagePage,
    ProviderType,
)
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.domain.mailbox.places import (
    LASTS,
    OF_A_USER,
    OF_ALL,
    Places,
)
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import BadRequestError

from ...clocks import NOW, Clock
from ...conftest import ADMIN, create_account


@pytest.fixture
def places(clock: Clock) -> Places:
    return Places(clock)


def test_a_place_is_named_and_stays_after_it_was_read(places: Places) -> None:
    """Asked again, as after an answer lost on the way, it is there."""
    cursor = places.keep("usr_1", "where it stands")
    assert len(cursor) <= 40
    for _ in range(2):
        assert places.at("usr_1", cursor) == "where it stands"


@pytest.mark.parametrize("change", [str.upper, lambda c: c[:-1], lambda _: "x_"])
def test_a_name_nobody_was_given_is_refused(
    places: Places, change: Callable[[str], str]
) -> None:
    cursor = places.keep("usr_1", "a")
    with pytest.raises(BadRequestError, match="^invalid cursor$"):
        places.at("usr_1", change(cursor))


def test_a_place_is_its_users_alone(places: Places) -> None:
    cursor = places.keep("usr_1", "a")
    with pytest.raises(BadRequestError, match="^invalid cursor$"):
        places.at("usr_2", cursor)
    assert places.at("usr_1", cursor) == "a"


def test_a_place_ends_a_day_after_its_last_use(places: Places, clock: Clock) -> None:
    used, left = places.keep("usr_1", "used"), places.keep("usr_1", "left")
    clock.now += LASTS / 2
    assert places.at("usr_1", used) == "used"
    clock.now += LASTS / 2 + LASTS / 4
    assert places.at("usr_1", used) == "used"
    with pytest.raises(BadRequestError):
        places.at("usr_1", left)
    assert len(places) == 1


def test_a_user_pushes_out_its_own_alone(places: Places) -> None:
    other = places.keep("usr_2", "other")
    mine = [places.keep("usr_1", str(n)) for n in range(OF_A_USER + 5)]
    assert len(places) == OF_A_USER + 1
    assert places.at("usr_2", other) == "other"
    assert places.at("usr_1", mine[5]) == "5"
    with pytest.raises(BadRequestError):
        places.at("usr_1", mine[4])


def test_the_places_of_all_have_a_bound(places: Places) -> None:
    names = [places.keep(f"usr_{n}", str(n)) for n in range(OF_ALL + 3)]
    assert len(places) == OF_ALL
    assert places.at(f"usr_{OF_ALL + 2}", names[-1]) == str(OF_ALL + 2)
    with pytest.raises(BadRequestError):
        places.at("usr_0", names[0])


def _mailbox() -> MemoryProvider:
    """An inbox of three mails."""
    return MemoryProvider(
        folders=[Folder(id="inbox", name="Inbox", role=FolderRole.INBOX)],
        messages=[
            Message(
                id=f"m{n}",
                account_id="",
                folder_ids=["inbox"],
                subject=f"Mail {n}",
                received=NOW - timedelta(hours=n),
            )
            for n in range(3)
        ],
    )


def _services() -> Services:
    return build_services(
        Settings(storage="memory"),
        provider_factory=lambda *_: _mailbox(),
        oauth_clients={},
    )


def _accounts(services: Services, number: int) -> list[str]:
    return [
        create_account(services.accounts, ProviderType.MEMORY, f"a{n}@example.org").id
        for n in range(number)
    ]


def _page(
    services: Services, access: Access, limit: int, cursor: str | None = None
) -> MessagePage:
    return asyncio.run(
        services.mailbox.list_all_messages(
            access, account_ids=None, folder_role=None, limit=limit, cursor=cursor
        )
    )


def test_the_cursor_of_a_list_is_short_whatever_the_accounts() -> None:
    """A model reads it with a page and writes it for the next."""
    services = _services()
    _accounts(services, 20)
    seen: list[tuple[str, str]] = []
    cursor: str | None = None
    while True:
        page = _page(services, ADMIN, 7, cursor)
        # Asked again it is the same page, as after an answer that was lost.
        assert _page(services, ADMIN, 7, cursor).items == page.items
        seen += [(m.account_id, m.id) for m in page.items]
        cursor = page.next_cursor
        if cursor is None:
            break
        assert len(cursor) <= 40
    assert len(seen) == len(set(seen)) == 60


def test_a_right_taken_since_reaches_no_further() -> None:
    """The place names an account the user may not read any more."""
    services = _services()
    ids = _accounts(services, 2)

    def reads(*accounts: str) -> Access:
        return Access("usr_1", "u", [Grant(accounts=[*accounts], allow=["mail.read"])])

    first = _page(services, reads(*ids), 1)
    rest = _page(services, reads(ids[0]), 50, first.next_cursor)

    assert rest.items
    assert {m.account_id for m in rest.items} == {ids[0]}
