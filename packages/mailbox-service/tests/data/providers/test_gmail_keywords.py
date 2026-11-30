"""The ``gmail`` adapter keeps keywords as labels below ``Keywords``:
those labels are no folders, a message's keywords are read from them and
written to them in one ``modify``, a move leaves them, and the change
feed names a message whose keyword labels changed."""

from __future__ import annotations

from datetime import UTC, datetime
from functools import partial

import pytest

from benethos_mailbox_service.data.models import MessageSummary, MessageUpdate
from benethos_mailbox_service.errors import (
    BadRequestError,
    NotFoundError,
)

from ...gmail_fake import FakeGmail
from . import gmail_adapter

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
adapter = partial(gmail_adapter.adapter, clock=lambda: 0.0, now=lambda: NOW)


def label_named(gmail: FakeGmail, name: str) -> str:
    return next(i for i, x in gmail.labels.items() if x["name"] == name)


def modifies(gmail: FakeGmail) -> int:
    return sum(1 for r in gmail.requests if r.url.path.endswith("/modify"))


async def changed(
    gmail: FakeGmail, message_id: str, changes: MessageUpdate
) -> MessageSummary:
    found = (await adapter(gmail).update_messages([message_id], changes))[message_id]
    assert isinstance(found, MessageSummary), found
    return found


# --- what is a folder ----------------------------------------------------------------


async def test_the_keywords_are_no_folders(gmail: FakeGmail) -> None:
    work = gmail.new_label("Work")
    parent = gmail.new_label("Keywords")
    keyword = gmail.new_label("Keywords/a")
    message_id = gmail.add_message(labels=("INBOX", work, keyword))
    provider = adapter(gmail)
    folders = {f.id for f in await provider.list_folders()}
    assert work in folders and not {parent, keyword} & folders
    states = await provider.folder_states()
    assert work in states and not {parent, keyword} & set(states)
    found = await provider.folders_of([message_id])
    assert set(found[message_id]) == {"INBOX", work, "ALL_MAIL"}


async def test_a_label_named_keywords_in_another_case_is_the_parent(
    gmail: FakeGmail,
) -> None:
    gmail.new_label("keywords")
    keyword = gmail.new_label("keywords/Due")
    message_id = gmail.add_message(labels=("INBOX", keyword))
    folders = {f.name for f in await adapter(gmail).list_folders()}
    assert not {"keywords", "Due"} & folders
    summary = await adapter(gmail).get_message(message_id)
    assert summary.keywords == ["Due"]


# --- reading -------------------------------------------------------------------------


async def test_list_message_and_thread_name_the_same_keywords(
    gmail: FakeGmail,
) -> None:
    gmail.new_label("Keywords")
    keyword = gmail.new_label("Keywords/Invoice")
    by_hand = gmail.new_label("Keywords/$answered")
    message_id = gmail.add_message(labels=("INBOX", keyword, by_hand))
    provider = adapter(gmail)
    listed = (await provider.list_messages("INBOX", limit=10, cursor=None)).items
    whole = await provider.get_message(message_id)
    thread = await provider.thread_messages(listed[0].thread_id or "", 10)
    # A mark Gmail does not keep reads as none, even when a label says so.
    assert listed[0].keywords == whole.keywords == ["Invoice"]
    assert thread.messages[0].keywords == ["Invoice"]


async def test_a_draft_keeps_its_mark_beside_its_keywords(gmail: FakeGmail) -> None:
    gmail.new_label("Keywords")
    keyword = gmail.new_label("Keywords/later")
    message_id = gmail.add_message(labels=("DRAFT", keyword))
    summary = await adapter(gmail).get_message(message_id)
    assert summary.keywords == ["later", "$draft"]


# --- writing -------------------------------------------------------------------------


async def test_a_new_keyword_makes_its_label_below_keywords(gmail: FakeGmail) -> None:
    message_id = gmail.add_message()
    summary = await changed(gmail, message_id, MessageUpdate(add_keywords=["Due"]))
    assert summary.keywords == ["Due"]
    names = [x["name"] for x in gmail.labels.values() if x["type"] == "user"]
    # The parent first, so that Gmail shows the keyword inside it.
    assert names == ["Keywords", "Keywords/Due"]
    assert label_named(gmail, "Keywords/Due") in gmail.messages[message_id]["labelIds"]
    # Not a folder.
    assert summary.folder_ids == ["INBOX", "ALL_MAIL"]


async def test_add_remove_and_replace(gmail: FakeGmail) -> None:
    message_id = gmail.add_message()
    await changed(gmail, message_id, MessageUpdate(add_keywords=["a", "b"]))
    summary = await changed(
        gmail, message_id, MessageUpdate(add_keywords=["c"], remove_keywords=["a"])
    )
    assert sorted(summary.keywords) == ["b", "c"]
    summary = await changed(gmail, message_id, MessageUpdate(keywords=["d", "B"]))
    # "B" is the keyword "b" it has, in the spelling of its label.
    assert sorted(summary.keywords) == ["b", "d"]
    summary = await changed(gmail, message_id, MessageUpdate(keywords=[]))
    assert summary.keywords == []
    # The labels stay in the mailbox, as Outlook keeps its categories.
    assert {"Keywords/a", "Keywords/c"} <= {x["name"] for x in gmail.labels.values()}


async def test_a_keyword_in_another_case_takes_its_label(gmail: FakeGmail) -> None:
    gmail.new_label("Keywords")
    keyword = gmail.new_label("Keywords/Invoice")
    message_id = gmail.add_message()
    summary = await changed(gmail, message_id, MessageUpdate(add_keywords=["INVOICE"]))
    assert summary.keywords == ["Invoice"]
    assert keyword in gmail.messages[message_id]["labelIds"]
    assert sum(1 for x in gmail.labels.values() if x["type"] == "user") == 2


async def test_a_label_another_request_just_made_is_taken(gmail: FakeGmail) -> None:
    gmail.new_label("Keywords")
    made = gmail.new_label("Keywords/due")
    gmail.unlisted_once = {made}
    message_id = gmail.add_message()
    summary = await changed(gmail, message_id, MessageUpdate(add_keywords=["due"]))
    assert summary.keywords == ["due"]
    assert made in gmail.messages[message_id]["labelIds"]


async def test_taking_off_a_keyword_it_lacks_changes_nothing(gmail: FakeGmail) -> None:
    message_id = gmail.add_message()
    summary = await changed(gmail, message_id, MessageUpdate(remove_keywords=["x"]))
    assert summary.keywords == []
    assert modifies(gmail) == 0
    assert all(x["type"] == "system" for x in gmail.labels.values())


async def test_a_move_keeps_the_keywords(gmail: FakeGmail) -> None:
    work = gmail.new_label("Work")
    message_id = gmail.add_message()
    await changed(gmail, message_id, MessageUpdate(add_keywords=["due"]))
    summary = await changed(gmail, message_id, MessageUpdate(folder_ids=[work]))
    assert summary.keywords == ["due"]
    assert set(summary.folder_ids) == {work, "ALL_MAIL"}


async def test_a_move_and_a_keyword_are_one_modify(gmail: FakeGmail) -> None:
    work = gmail.new_label("Work")
    message_id = gmail.add_message()
    summary = await changed(
        gmail,
        message_id,
        MessageUpdate(folder_ids=[work], add_keywords=["due"], unread=False),
    )
    assert summary.keywords == ["due"] and summary.unread is False
    assert set(summary.folder_ids) == {work, "ALL_MAIL"}
    assert modifies(gmail) == 1


@pytest.mark.parametrize("note", ["$MDNSent", "$HasAttachment"])
async def test_a_note_of_the_server_makes_no_label(gmail: FakeGmail, note: str) -> None:
    message_id = gmail.add_message()
    summary = await changed(gmail, message_id, MessageUpdate(add_keywords=[note]))
    assert summary.keywords == []
    assert all(x["type"] == "system" for x in gmail.labels.values())
    made = [r for r in gmail.requests if r.method == "POST"]
    assert not any(r.url.path.endswith("/labels") for r in made)


async def test_a_name_gmail_refuses_is_a_bad_request(gmail: FakeGmail) -> None:
    message_id = gmail.add_message()
    provider = adapter(gmail)
    # Gmail cuts a space off the end of a label's name.
    found = await provider.update_messages(
        [message_id], MessageUpdate(add_keywords=["due "])
    )
    assert isinstance(found[message_id], BadRequestError)
    assert all(x["type"] == "system" for x in gmail.labels.values())


# --- the place of the keywords is no folder ------------------------------------------


@pytest.mark.parametrize("name", ["Keywords", "keywords"])
async def test_no_folder_named_keywords_at_the_top(gmail: FakeGmail, name: str) -> None:
    provider = adapter(gmail)
    with pytest.raises(BadRequestError):
        await provider.create_folder(name, None)
    work = gmail.new_label("Work")
    with pytest.raises(BadRequestError):
        await provider.update_folder(work, name, None)
    assert gmail.labels[work]["name"] == "Work"


async def test_a_folder_name_with_a_space_at_its_end_is_refused(
    gmail: FakeGmail,
) -> None:
    provider = adapter(gmail)
    work = gmail.new_label("Work")
    with pytest.raises(BadRequestError):
        await provider.create_folder("Keywords ", None)
    with pytest.raises(BadRequestError):
        await provider.update_folder(work, "Work ", None)
    changing = [r for r in gmail.requests if r.method in ("POST", "PATCH")]
    assert not any("/labels" in r.url.path for r in changing)
    assert gmail.labels[work]["name"] == "Work"


async def test_the_keyword_labels_are_out_of_reach_of_folders(
    gmail: FakeGmail,
) -> None:
    parent = gmail.new_label("Keywords")
    keyword = gmail.new_label("Keywords/due")
    work = gmail.new_label("Work")
    provider = adapter(gmail)
    with pytest.raises(NotFoundError):
        await provider.create_folder("inside", parent)
    with pytest.raises(NotFoundError):
        await provider.update_folder(keyword, "renamed", None)
    with pytest.raises(NotFoundError):
        await provider.delete_folder(keyword)
    # Inside another folder, the name is free.
    made = await provider.create_folder("Keywords", work)
    assert gmail.labels[made.id]["name"] == "Work/Keywords"


# --- the change feed -----------------------------------------------------------------


async def test_a_keyword_changes_the_message_in_each_of_its_folders(
    gmail: FakeGmail,
) -> None:
    work = gmail.new_label("Work")
    message_id = gmail.add_message(labels=("INBOX", work))
    provider = adapter(gmail)
    tokens = {
        f: (await provider.folder_changes(f, None)).token for f in ("INBOX", work)
    }
    await changed(gmail, message_id, MessageUpdate(add_keywords=["due"]))
    await changed(gmail, message_id, MessageUpdate(remove_keywords=["due"]))
    for folder, token in tokens.items():
        found = await provider.folder_changes(folder, token)
        assert [m.id for m in found.changed] == [message_id], folder
        assert found.removed == [], folder
    states = await provider.folder_states()
    assert not {label_named(gmail, "Keywords/due")} & set(states)
