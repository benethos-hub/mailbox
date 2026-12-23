"""The IMAP adapter moves a message to the folder of folder_ids and gives
its new id (CONCEPT 4.1, 6.3)."""

from __future__ import annotations

import imaplib
import re

import pytest
from imapclient import literal

from benethos_mailbox_service.data.models import MessageUpdate
from benethos_mailbox_service.data.protocols.imap.responses import new_uids, uid_set
from benethos_mailbox_service.data.providers.imap import mappers
from benethos_mailbox_service.errors import (
    NotFoundError,
    NotSupportedError,
    ProviderError,
)

from ...imap_fake import FakeMailBox
from .imap_adapter import provider
from .provider_helpers import update

SENT = mappers.folder_id("Sent")
MESSAGE = mappers.message_id("INBOX", 7, 3)

# --- COPYUID, pure -----------------------------------------------------------


def test_uid_sets() -> None:
    assert uid_set("3:5,9", 4) == [3, 4, 5, 9]
    assert uid_set("7", 1) == [7]
    assert uid_set("5:3", 3) == [5, 4, 3]


@pytest.mark.parametrize(
    "reported",
    [[b"1 3 12"], [b"[COPYUID 1 2:4 11:13] Copy completed"], [b"1 4,3 13,12"]],
)
def test_new_uid_from_copyuid(reported: list[bytes]) -> None:
    assert new_uids(reported, [2, 3, 4])[3] == 12


def test_no_copyuid() -> None:
    assert new_uids([b"Move completed"], [3]) == {}


@pytest.mark.parametrize(
    "sets",
    [
        "1:200000 1:200000",
        "3:4 12:13",
        "9 12",
        "3 12:13",
        "3, 12",
        "3,,3 12",
        ": :",
        f"{'9' * 5000} 12",
    ],
)
def test_a_server_that_names_more_or_nonsense_named_no_new_id(sets: str) -> None:
    """Asked for one message: what goes beyond is not written out, and the
    mail is moved already, so nothing is raised."""
    assert new_uids([f"COPYUID 9 {sets}".encode()], [3]) == {}
    assert new_uids([b"COPYUID 9 3:4,7 12:13,20"], [3, 4, 7]) == {3: 12, 4: 13, 7: 20}


# --- the IMAP adapter ---------------------------------------------------------


async def test_move_with_move(server: FakeMailBox) -> None:
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    assert 3 not in server.folders["INBOX"].messages
    new_uid = max(server.folders["Sent"].messages)
    assert summary.id == mappers.message_id("Sent", 1, new_uid)
    assert summary.folder_ids == [SENT]
    assert summary.subject == "Invoice 3"
    assert ("move", (3,), "Sent") in server.calls


async def test_move_with_uidplus_expunges_only_this_message(
    server: FakeMailBox,
) -> None:
    server.announced = ["IMAP4REV1", "UIDPLUS"]
    # Another client marked a message deleted and has not expunged yet.
    raw, _ = server.folders["INBOX"].messages[4]
    server.folders["INBOX"].messages[4] = (raw, ("\\Deleted",))
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    assert summary.folder_ids == [SENT]
    assert 3 not in server.folders["INBOX"].messages
    assert 4 in server.folders["INBOX"].messages
    assert ("expunge", (3,)) in server.calls


async def test_no_move_without_move_or_uidplus(server: FakeMailBox) -> None:
    """Refused before the flags are stored: nothing changes."""
    server.announced = ["IMAP4REV1"]
    _, flags = server.folders["INBOX"].messages[3]
    with pytest.raises(NotSupportedError, match="neither MOVE nor UIDPLUS"):
        await update(
            provider(server),
            MESSAGE,
            MessageUpdate(folder_ids=[SENT], starred=True, unread=False),
        )
    assert server.folders["INBOX"].messages[3][1] == flags
    assert not [c for c in server.calls if c[0] == "store"]


async def test_a_move_failing_after_the_flags_says_so(
    server: FakeMailBox, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(uids: list[int], target: str) -> bytes:
        raise imaplib.IMAP4.error("NO [SERVERBUG] the move failed")

    monkeypatch.setattr(server, "move", refused)
    with pytest.raises(ProviderError, match="the flags are changed, the folder is not"):
        await update(
            provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT], starred=True)
        )
    assert "\\Flagged" in server.folders["INBOX"].messages[3][1]


async def test_without_copyuid_found_by_message_id(server: FakeMailBox) -> None:
    server.copyuid = False
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    new_uid = max(server.folders["Sent"].messages)
    assert summary.id == mappers.message_id("Sent", 1, new_uid)


async def test_a_copyuid_beyond_what_was_moved_counts_as_none(
    server: FakeMailBox, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = server.move

    def boasting(uids: list[int], target: str) -> bytes:
        real(uids, target)
        server._imap.untagged_responses["COPYUID"] = [b"1 1:200000 1:200000"]
        return b"Done"

    monkeypatch.setattr(server, "move", boasting)
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    new_uid = max(server.folders["Sent"].messages)
    assert summary.id == mappers.message_id("Sent", 1, new_uid)


async def test_without_copyuid_a_message_id_with_a_brace_is_found(
    server: FakeMailBox,
) -> None:
    """The Message-ID goes to the search as a literal, so a brace in it
    leaves the command whole."""
    server.copyuid = False
    raw, flags = server.folders["INBOX"].messages[3]
    odd = re.sub(rb"Message-ID: <[^>]*>", b"Message-ID: <{9}@example.org>", raw)
    server.folders["INBOX"].messages[3] = (odd, flags)
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    new_uid = max(server.folders["Sent"].messages)
    assert summary.id == mappers.message_id("Sent", 1, new_uid)
    [words] = [c[1] for c in server.calls if c[0] == "search"]
    assert type(words[2]) is literal and words[2] == b"<{9}@example.org>"


async def test_a_message_id_a_search_cannot_carry_is_not_looked_for(
    server: FakeMailBox,
) -> None:
    server.copyuid = False
    raw, flags = server.folders["INBOX"].messages[3]
    foreign = raw.replace(b"Message-ID: <", "Message-ID: <ä".encode())
    server.folders["INBOX"].messages[3] = (foreign, flags)
    await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    assert 3 not in server.folders["INBOX"].messages
    assert len(server.folders["Sent"].messages) == 1
    assert not [c for c in server.calls if c[0] == "search"]


@pytest.mark.parametrize("by_id", [True, False])
async def test_a_retried_move_that_went_through_is_done(
    server: FakeMailBox, by_id: bool
) -> None:
    """The answer to the MOVE was lost: the message is in the target, under
    its new id, or without one where the server cannot find it."""
    raw, flags = server.folders["INBOX"].messages[3]
    if not by_id:
        raw = re.sub(rb"Message-ID: <[^>]*>\r?\n", b"", raw)
        server.folders["INBOX"].messages[3] = (raw, flags)
    server.lose_the_reply("move")
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[SENT]))
    assert summary.folder_ids == [SENT] and summary.subject == "Invoice 3"
    [new_uid] = server.folders["Sent"].messages
    if by_id:
        assert summary.id == mappers.message_id("Sent", 1, new_uid)
    assert len([c for c in server.calls if c[0] == "move"]) == 1


async def test_a_message_that_was_never_there_is_not_moved_by_a_retry(
    server: FakeMailBox,
) -> None:
    server.lose_the_reply("move")
    missing_id = mappers.message_id("INBOX", 7, 99)
    outcome = await provider(server).update_messages(
        [MESSAGE, missing_id], MessageUpdate(folder_ids=[SENT])
    )
    assert isinstance(outcome[missing_id], NotFoundError)
    assert not isinstance(outcome[MESSAGE], Exception)


async def test_a_message_expunged_meanwhile_is_answered_as_missing(
    server: FakeMailBox,
) -> None:
    stored = server.add_flags

    def and_expunged_by_another_client(*args: object, **kwargs: object) -> None:
        stored(*args, **kwargs)  # type: ignore[arg-type]
        del server.folders["INBOX"].messages[3]

    server.add_flags = and_expunged_by_another_client  # type: ignore[method-assign]
    outcome = await provider(server).update_messages(
        [MESSAGE], MessageUpdate(unread=False)
    )
    assert isinstance(outcome[MESSAGE], NotFoundError)


async def test_flags_and_move_in_one_patch(server: FakeMailBox) -> None:
    summary = await update(
        provider(server),
        MESSAGE,
        MessageUpdate(unread=False, starred=True, folder_ids=[SENT]),
    )
    assert (summary.unread, summary.starred, summary.folder_ids) == (
        False,
        True,
        [SENT],
    )


async def test_moving_into_its_own_folder_changes_nothing(
    server: FakeMailBox,
) -> None:
    inbox = mappers.folder_id("INBOX")
    summary = await update(provider(server), MESSAGE, MessageUpdate(folder_ids=[inbox]))
    assert summary.id == MESSAGE
    assert not any(c[0] == "move" for c in server.calls)


@pytest.mark.parametrize(
    ("folder_ids", "error"),
    [
        ([SENT, mappers.folder_id("INBOX")], NotSupportedError),
        ([mappers.folder_id("Nowhere")], NotFoundError),
    ],
)
async def test_bad_targets(
    server: FakeMailBox,
    folder_ids: list[str],
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        await update(provider(server), MESSAGE, MessageUpdate(folder_ids=folder_ids))
    assert 3 in server.folders["INBOX"].messages


@pytest.mark.parametrize(
    "change",
    [
        MessageUpdate(add_folder_ids=[SENT]),
        MessageUpdate(add_folder_ids=[SENT], remove_folder_ids=["INBOX"]),
    ],
)
async def test_an_imap_message_is_moved_not_given_more_folders(
    server: FakeMailBox, change: MessageUpdate
) -> None:
    with pytest.raises(NotSupportedError, match="exactly one folder"):
        await update(provider(server), MESSAGE, change)
    assert 3 in server.folders["INBOX"].messages
