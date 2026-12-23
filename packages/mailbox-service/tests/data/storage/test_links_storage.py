"""The repository of links to attachments: one contract, the same tests
for the in-memory and the SQLite implementation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from benethos_mailbox_service.data.models import Account, ApiToken, ProviderType, User
from benethos_mailbox_service.data.storage import (
    LinkRepository,
    Repositories,
    StoredLink,
)

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def link(name: str, seconds: int = 120) -> StoredLink:
    return StoredLink(
        id=f"lnk_{name}",
        secret_hash=f"hash-{name}",
        account_id="acc_1",
        message_id="msg_1",
        attachment_id="att_1",
        token_id="tok_1",
        expires_at=NOW + timedelta(seconds=seconds),
    )


@pytest.fixture
def links(repositories: Repositories) -> LinkRepository:
    repositories.accounts.add(
        Account(id="acc_1", provider=ProviderType.IMAP, email="a@example.com")
    )
    repositories.users.save(User(id="usr_1", name="u"))
    repositories.tokens.save(
        ApiToken(id="tok_1", user_id="usr_1", name="t", token_hash="h", created_at=NOW)
    )
    return repositories.links


def test_a_link_is_found_by_the_digest_of_its_secret(links: LinkRepository) -> None:
    links.add(link("a"))
    assert links.find("hash-a") == link("a")
    assert links.find("hash-b") is None


def test_a_link_is_used_once(links: LinkRepository) -> None:
    links.add(link("a"))
    assert links.redeem("lnk_a", NOW, "203.0.113.1") is True
    assert links.redeem("lnk_a", NOW, "203.0.113.2") is False
    found = links.find("hash-a")
    assert found is not None
    assert found.redeemed_at == NOW and found.redeemed_by == "203.0.113.1"


def test_a_link_released_holds_again(links: LinkRepository) -> None:
    links.add(link("a"))
    links.redeem("lnk_a", NOW, "203.0.113.1")
    links.release("lnk_a")
    assert links.find("hash-a") == link("a")
    assert links.redeem("lnk_a", NOW, "203.0.113.2") is True
    links.release("lnk_unknown")


def test_a_link_cannot_be_used_once_it_ended(links: LinkRepository) -> None:
    links.add(link("a", seconds=60))
    assert links.redeem("lnk_a", NOW + timedelta(seconds=60), "x") is False
    assert links.redeem("lnk_unknown", NOW, "x") is False


def test_the_purge_takes_the_links_that_ended_used_or_not(
    links: LinkRepository,
) -> None:
    for name, seconds in (("used", 60), ("ended", 60), ("kept", 120)):
        links.add(link(name, seconds))
    links.redeem("lnk_used", NOW, "x")
    assert links.purge(NOW + timedelta(seconds=60)) == 2
    assert links.find("hash-kept") is not None
    assert links.find("hash-used") is None and links.find("hash-ended") is None


def test_a_link_in_use_outlasts_a_purge_and_can_be_given_back(
    links: LinkRepository,
) -> None:
    links.add(link("a", seconds=120))
    links.redeem("lnk_a", NOW, "x")
    assert links.purge(NOW + timedelta(seconds=1)) == 0
    # Used, so nobody else gets it meanwhile.
    assert links.redeem("lnk_a", NOW + timedelta(seconds=2), "y") is False
    links.release("lnk_a")
    assert links.find("hash-a") == link("a")


def test_a_link_of_a_connection_keeps_its_user_and_app(
    links: LinkRepository,
) -> None:
    made = StoredLink(
        id="lnk_c",
        secret_hash="hash-c",
        account_id="acc_1",
        message_id="msg_1",
        attachment_id="att_1",
        token_id=None,
        expires_at=NOW + timedelta(seconds=120),
        user_id="usr_1",
        connection="app-1",
    )
    links.add(made)
    assert links.find("hash-c") == made
    assert links.redeem("lnk_c", NOW, "203.0.113.1") is True
