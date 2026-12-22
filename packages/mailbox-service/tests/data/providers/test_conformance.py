"""Every adapter through its fake, held to the same contract towards the
domain (docs/mailbox-service/UNIFORM.md section 7): the folders, the summaries and the
messages it hands on, its pages, a missing message, and the protocols
behind the capabilities it announces. What a client sees of the rules,
`501` among them, is held by ``tests/integration/test_conformance.py``."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.data.models import FolderRole, MessageUpdate
from benethos_mailbox_service.data.providers import (
    PROTOCOLS,
    Capability,
    Deletes,
    Reads,
    Writes,
    rules,
)
from benethos_mailbox_service.data.providers.gmail import reading as gmail_reading
from benethos_mailbox_service.data.providers.jmap import mappers as jmap_mappers
from benethos_mailbox_service.errors import (
    BadRequestError,
    MailboxServiceError,
    NotFoundError,
)

from ...conformance_helpers import (
    KINDS,
    OWN_SERVER,
    Box,
    box,
    file_alone,
    inline_only,
    mail,
)


@pytest.fixture(params=KINDS)
def found(request: pytest.FixtureRequest) -> Box:
    return box(request.param)


async def inbox_of(adapter: Reads) -> str:
    folders = await adapter.list_folders()
    return next(f.id for f in folders if f.role is FolderRole.INBOX)


async def test_the_folders_hang_together(found: Box) -> None:
    folders = await found.make().list_folders()
    ids = [f.id for f in folders]
    assert len(ids) == len(set(ids))
    assert [f.role for f in folders].count(FolderRole.INBOX) == 1
    assert all(f.parent_id is None or f.parent_id in ids for f in folders)


async def test_a_summary_and_its_message_agree(found: Box) -> None:
    found.put(mail("Agree"))
    adapter = found.make()
    inbox = await inbox_of(adapter)
    page = await adapter.list_messages(inbox, limit=10, cursor=None)
    [summary] = [m for m in page.items if m.subject == "Agree"]
    assert inbox in summary.folder_ids
    assert summary.date is None or summary.date.tzinfo is not None
    message = await adapter.get_message(summary.id)
    assert (message.id, message.subject) == (summary.id, "Agree")
    assert message.folder_ids == summary.folder_ids
    assert message.message_id_header == "<Agree@example.com>"
    raw = await adapter.get_raw(summary.id)
    assert b"<Agree@example.com>" in raw


@pytest.mark.parametrize("kind", [k for k in KINDS if k != "pop3"])
async def test_a_list_counts_attachments_as_the_message_does(kind: str) -> None:
    """A real attachment, not an image the body shows (UNIFORM 6.10).
    A POP3 list reads the headers alone and guesses from them."""
    found = box(kind)
    found.put(inline_only("Inline"))
    found.put(file_alone("File"))
    adapter = found.make()
    page = await adapter.list_messages(await inbox_of(adapter), limit=10, cursor=None)
    listed = {m.subject: m for m in page.items}
    for subject, real in (("Inline", False), ("File", True)):
        assert listed[subject].has_attachments is real, subject
        message = await adapter.get_message(listed[subject].id)
        assert message.has_attachments is real, subject


async def test_pages_hand_on_each_mail_once(found: Box) -> None:
    for n in (1, 2, 3):
        found.put(mail(f"Page {n}"))
    adapter = found.make()
    inbox = await inbox_of(adapter)
    seen: list[str] = []
    cursor = None
    for _ in range(5):
        page = await adapter.list_messages(inbox, limit=1, cursor=cursor)
        seen += [m.id for m in page.items]
        cursor = page.next_cursor
        if cursor is None:
            break
    assert len(seen) == 3 == len(set(seen))


async def test_summaries_by_id_are_the_rows_of_the_list(found: Box) -> None:
    for subject in ("By id 1", "By id 2", "Purged"):
        found.put(mail(subject))
    adapter = found.make()
    inbox = await inbox_of(adapter)
    page = await adapter.list_messages(inbox, limit=10, cursor=None)
    [purged] = [m.id for m in page.items if m.subject == "Purged"]
    assert isinstance(adapter, Deletes)
    await adapter.delete_messages([purged], True)
    listed = {m.id: m for m in page.items if m.id != purged}
    found_by_id = await adapter.summaries([*listed, purged, "no-such-id"])
    assert found_by_id == listed


async def test_a_message_deleted_for_good_is_not_found(found: Box) -> None:
    found.put(mail("Gone"))
    adapter = found.make()
    page = await adapter.list_messages(await inbox_of(adapter), limit=10, cursor=None)
    [summary] = [m for m in page.items if m.subject == "Gone"]
    assert isinstance(adapter, Deletes)
    outcome = await adapter.delete_messages([summary.id], True)
    assert outcome == {summary.id: None}
    with pytest.raises(NotFoundError):
        await adapter.get_message(summary.id)


async def test_a_change_answers_every_id_it_was_given(found: Box) -> None:
    adapter = found.make()
    if not isinstance(adapter, Writes):
        # POP3: it deletes, and changes nothing else.
        able = await adapter.abilities()
        assert not able.has(Capability.READ_STATE)
        assert not able.has(Capability.MOVE)
        return
    found.put(mail("Change"))
    page = await adapter.list_messages(await inbox_of(adapter), limit=10, cursor=None)
    [summary] = [m for m in page.items if m.subject == "Change"]
    outcome = await adapter.update_messages(
        [summary.id, "no-such-id"], MessageUpdate(starred=True)
    )
    assert set(outcome) == {summary.id, "no-such-id"}
    changed = outcome[summary.id]
    assert not isinstance(changed, MailboxServiceError) and changed.starred
    assert isinstance(outcome["no-such-id"], MailboxServiceError)


async def test_each_capability_has_its_protocol(found: Box) -> None:
    adapter = found.make()
    able = await adapter.abilities()
    assert able.capabilities, "every kind of mailbox can do something"
    for capability in able.capabilities:
        if capability is Capability.THREADS and adapter.indexed_threads:
            continue  # the domain keeps them in its index
        assert isinstance(adapter, PROTOCOLS.get(capability, Reads)), capability


async def test_what_is_written_is_read(found: Box) -> None:
    able = await found.make().abilities()
    assert set(able.marks.written) <= set(able.marks.read)
    if able.marks.written:
        assert able.has(Capability.READ_STATE)


# The memory adapter keeps what a test hands it and reads no header.
READERS = [k for k in KINDS if k != "memory"]


@pytest.mark.parametrize("kind", READERS)
async def test_the_sender_check_reads_the_own_entry_alone(kind: str) -> None:
    found = box(kind)
    entry = f"{found.authserv_id}; dmarc=pass header.from=example.com"
    own = ("Authentication-Results", entry)
    found.put(mail("Passed", headers=[own]))
    other = (
        "Authentication-Results",
        f"{found.authserv_id}; dmarc=fail header.from=example.com",
    )
    found.put(mail("Twice", headers=[own, other]))
    adapter = found.make()
    page = await adapter.list_messages(await inbox_of(adapter), limit=10, cursor=None)
    listed = {m.subject: m for m in page.items}
    assert listed["Passed"].sender_check.result == "pass"
    assert listed["Passed"].sender_check.domain == "example.com"
    assert listed["Twice"].sender_check.reason == "several_entries"
    for summary in listed.values():
        message = await adapter.get_message(summary.id)
        assert message.sender_check == summary.sender_check, summary.subject
    assert (await adapter.abilities()).has(Capability.SENDER_CHECK)


@pytest.mark.parametrize("kind", READERS)
async def test_a_from_with_two_addresses_is_unreadable(kind: str) -> None:
    """docs/mailbox-service/CONCEPT.md 6.3: one address in From, or no judgement."""
    found = box(kind)
    entry = f"{found.authserv_id}; dmarc=pass header.from=example.org"
    found.put(
        mail(
            "Two",
            headers=[("Authentication-Results", entry)],
            sender="a@example.org, b@example.net",
        )
    )
    adapter = found.make()
    page = await adapter.list_messages(await inbox_of(adapter), limit=10, cursor=None)
    [summary] = page.items
    assert summary.sender_check.reason == "unreadable"
    message = await adapter.get_message(summary.id)
    assert message.sender_check == summary.sender_check


@pytest.mark.parametrize("kind", ["imap", "pop3", "jmap"])
async def test_without_the_servers_name_the_sender_check_cannot_tell(
    kind: str,
) -> None:
    found = box(kind, named=False)
    entry = f"{OWN_SERVER}; dmarc=pass header.from=example.com"
    found.put(mail("Unnamed", headers=[("Authentication-Results", entry)]))
    adapter = found.make()
    page = await adapter.list_messages(await inbox_of(adapter), limit=10, cursor=None)
    [summary] = page.items
    assert summary.sender_check.result == "unknown"
    assert summary.sender_check.reason == "account"
    assert not (await adapter.abilities()).has(Capability.SENDER_CHECK)


def test_an_id_with_a_line_break_at_its_end_is_none() -> None:
    """``$`` in a pattern also matches before one."""
    assert gmail_reading.is_id("18f0a") and not gmail_reading.is_id("18f0a\n")
    assert jmap_mappers.is_id("M1") and not jmap_mappers.is_id("M1\n")
    with pytest.raises(BadRequestError):
        rules.atoms_only(MessageUpdate.model_construct(add_keywords=["Work\n"]))
