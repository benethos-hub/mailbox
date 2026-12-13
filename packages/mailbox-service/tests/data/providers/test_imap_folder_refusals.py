"""Folders over IMAP, a name the server refuses at CREATE or RENAME:
taken, also but for its case, the caller's to change, or the server's
failure, read by its response code. A dropped connection stays one."""

from __future__ import annotations

import imaplib

import pytest

from benethos_mailbox_service.errors import (
    BadRequestError,
    ConflictError,
    ProviderError,
    ProviderUnavailableError,
)

from ...imap_fake import FakeMailBox
from .imap_adapter import provider


async def test_a_name_the_server_refuses_as_taken_is_a_conflict(
    server: FakeMailBox,
) -> None:
    """A server that compares more names without case: its refusal with
    the response code of RFC 5530 is the conflict of a listed name."""
    imap = provider(server)
    projekte = await imap.create_folder("Projekte", None)

    def taken(*names: str) -> bytes:
        raise imaplib.IMAP4.error(
            "create failed: [ALREADYEXISTS] Mailbox 'projekte' already exists."
        )

    server.create_folder = taken  # type: ignore[method-assign]
    server.rename_folder = taken  # type: ignore[method-assign]
    with pytest.raises(ConflictError, match="projekte"):
        await imap.create_folder("projekte", None)
    with pytest.raises(ConflictError, match="Kunden"):
        await imap.update_folder(projekte.id, "Kunden", None)


async def test_a_name_taken_but_for_its_case_is_taken_whatever_the_server_says(
    server: FakeMailBox,
) -> None:
    # Measured on Stalwart: a name that differs by case alone is refused
    # with a code that does not say the name is taken.
    imap = provider(server)
    await imap.create_folder("Projekte", None)
    kunden = await imap.create_folder("Kunden", None)

    def held(*names: str) -> bytes:
        raise imaplib.IMAP4.error(
            "create failed: [CONTACTADMIN] Unique key is held by another document"
        )

    server.create_folder = held  # type: ignore[method-assign]
    server.rename_folder = held  # type: ignore[method-assign]
    with pytest.raises(ConflictError, match="projekte"):
        await imap.create_folder("projekte", None)
    with pytest.raises(ConflictError, match="PROJEKTE"):
        await imap.update_folder(kunden.id, "PROJEKTE", None)


async def test_a_refusal_without_a_name_alike_stays_its_error(
    server: FakeMailBox,
) -> None:
    imap = provider(server)
    kunden = await imap.create_folder("Kunden", None)

    def held(*names: str) -> bytes:
        raise imaplib.IMAP4.error("create failed: [CONTACTADMIN] the store failed")

    server.create_folder = held  # type: ignore[method-assign]
    server.rename_folder = held  # type: ignore[method-assign]
    for attempt in (
        imap.create_folder("Projekte", None),
        # A folder renamed in its case alone is no other folder's name.
        imap.update_folder(kunden.id, "KUNDEN", None),
    ):
        with pytest.raises(ProviderError) as raised:
            await attempt
        assert not isinstance(raised.value, ConflictError)


async def test_a_dropped_connection_stays_one_beside_a_name_alike(
    server: FakeMailBox,
) -> None:
    imap = provider(server)
    await imap.create_folder("Projekte", None)

    def dropped(name: str) -> bytes:
        raise imaplib.IMAP4.abort("socket error: EOF")

    server.create_folder = dropped  # type: ignore[method-assign]
    with pytest.raises(ProviderUnavailableError):
        await imap.create_folder("projekte", None)


async def test_another_refusal_of_the_server_stays_its_error(
    server: FakeMailBox,
) -> None:
    def refused(name: str) -> bytes:
        raise imaplib.IMAP4.error("create failed: [LIMIT] too many folders")

    server.create_folder = refused  # type: ignore[method-assign]
    with pytest.raises(ProviderError) as raised:
        await provider(server).create_folder("Kunden", None)
    assert not isinstance(raised.value, ConflictError)


@pytest.mark.parametrize(
    "answer",
    [
        "create failed: Mailbox name is too long.",
        "create failed: [CANNOT] Mailbox name is not allowed",
        "create failed: [cannot] lower case is the same code",
    ],
)
async def test_a_name_the_server_cannot_take_is_the_callers_to_change(
    server: FakeMailBox, answer: str
) -> None:
    imap = provider(server)
    kunden = await imap.create_folder("Kunden", None)

    def refused(*names: str) -> bytes:
        raise imaplib.IMAP4.error(answer)

    server.create_folder = refused  # type: ignore[method-assign]
    server.rename_folder = refused  # type: ignore[method-assign]
    with pytest.raises(BadRequestError) as raised:
        await imap.create_folder("Projekte", None)
    # The server's words, as before.
    assert answer in raised.value.message
    with pytest.raises(BadRequestError):
        await imap.update_folder(kunden.id, "Projekte", None)


@pytest.mark.parametrize(
    "code",
    ["SERVERBUG", "UNAVAILABLE", "CONTACTADMIN", "OVERQUOTA", "LIMIT", "NOPERM"],
)
async def test_a_refusal_with_another_code_stays_the_servers_failure(
    server: FakeMailBox, code: str
) -> None:
    def refused(name: str) -> bytes:
        raise imaplib.IMAP4.error(f"create failed: [{code}] no")

    server.create_folder = refused  # type: ignore[method-assign]
    with pytest.raises(ProviderError) as raised:
        await provider(server).create_folder("Kunden", None)
    assert type(raised.value) is ProviderError


async def test_a_dropped_connection_at_create_stays_one(server: FakeMailBox) -> None:
    def dropped(name: str) -> bytes:
        raise imaplib.IMAP4.abort("create failed: socket error: EOF")

    server.create_folder = dropped  # type: ignore[method-assign]
    with pytest.raises(ProviderUnavailableError):
        await provider(server).create_folder("Kunden", None)
