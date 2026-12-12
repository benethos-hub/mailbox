"""``live/mailbox-agents/clone.py`` with a source over IMAP directly: the
names of IMAP, the folders it lists and their roles, the messages of a
folder and a message as it came, read with ``EXAMINE`` and
``BODY.PEEK`` alone. No mail server: its answers are written out here."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from .agents_helpers import clone_script


@pytest.fixture(scope="module")
def imap_parts() -> Iterator[SimpleNamespace]:
    """The parts the source over IMAP needs: ``imap`` and ``source``."""
    with clone_script():
        yield SimpleNamespace(
            imap=sys.modules["agents_common.clone_imap"],
            source=sys.modules["agents_common.clone_source"],
        )


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("INBOX", "INBOX"),
        ("Gelöscht", "Gel&APY-scht"),
        ("Tom & Jerry", "Tom &- Jerry"),
        ("日本語", "&ZeVnLIqe-"),
    ],
)
def test_a_folder_name_is_written_in_modified_utf_7_and_read_back(
    imap_parts: SimpleNamespace, text: str, written: str
) -> None:
    assert imap_parts.imap.encoded(text) == written
    assert imap_parts.imap.decoded(written) == text


class Listing:
    """A server that answers LIST with ``lines``, NAMESPACE with
    ``prefix`` and STATUS with three messages a folder."""

    def __init__(self, *lines: str, prefix: str = "") -> None:
        self.lines = [line.encode() for line in lines]
        self.prefix = prefix

    def list(self) -> tuple[str, list[bytes]]:
        return "OK", self.lines

    def namespace(self) -> tuple[str, list[bytes]]:
        return "OK", [f'(("{self.prefix}" "/")) NIL NIL'.encode()]

    def status(self, name: str, _: str) -> tuple[str, list[bytes]]:
        return "OK", [f"{name} (MESSAGES 3)".encode()]


def chosen(imap_parts: SimpleNamespace, server: Listing) -> dict[str, str | None]:
    folders = imap_parts.imap.ImapSource(server).folders()
    taken = imap_parts.source.chosen_folders(folders, [], [])
    return {f.path: f.role for f in taken}


def test_the_folders_below_trash_junk_and_the_archive_stay_out(
    imap_parts: SimpleNamespace,
) -> None:
    server = Listing(
        r'(\HasNoChildren) "/" "INBOX"',
        r'(\HasNoChildren \Sent) "/" "Sent"',
        r'(\HasChildren \Trash) "/" "Trash"',
        r'(\HasNoChildren) "/" "Trash/Old"',
        r'(\HasChildren \Archive) "/" "Archive"',
        r'(\HasNoChildren) "/" "Archive/2025"',
        r'(\HasChildren \Junk) "/" "Spam"',
        r'(\HasNoChildren) "/" "Spam/Kept"',
        r'(\HasChildren) "/" "Papierkorb"',
        r'(\HasNoChildren) "/" "Papierkorb/Alt"',
        r'(\HasNoChildren) "/" "Postausgang"',
        r'(\HasChildren) "/" "Projects"',
        r'(\HasNoChildren) "/" "Projects/Archive-notes"',
        r'(\HasNoChildren) "/" "Trashcan"',
    )
    # The trash is the folder flagged as such: Papierkorb is one of its own.
    assert chosen(imap_parts, server) == {
        "INBOX": "inbox",
        "Papierkorb": None,
        "Papierkorb/Alt": None,
        "Projects": None,
        "Projects/Archive-notes": None,
        "Sent": "sent",
        "Trashcan": None,
    }


def roles(imap_parts: SimpleNamespace, *lines: str) -> dict[str, str | None]:
    folders = imap_parts.imap.ImapSource(Listing(*lines)).folders()
    return {f.path: f.role for f in folders}


def test_a_name_gives_a_role_at_the_top_alone(imap_parts: SimpleNamespace) -> None:
    assert roles(
        imap_parts,
        r'(\HasNoChildren) "/" "INBOX"',
        r'(\HasNoChildren \Sent) "/" "Sent Items"',
        r'(\HasChildren) "/" "Clients"',
        r'(\HasNoChildren) "/" "Clients/Sent"',
        r'(\HasNoChildren) "/" "Clients/Archive"',
    ) == {
        "Clients": None,
        "Clients/Archive": None,
        "Clients/Sent": None,
        "INBOX": "inbox",
        "Sent Items": "sent",
    }


def test_a_name_gives_only_a_role_no_flag_carries(imap_parts: SimpleNamespace) -> None:
    flagged = roles(
        imap_parts,
        r'(\HasNoChildren \Sent) "/" "Sent"',
        r'(\HasNoChildren \Trash) "/" "Trash"',
        r'(\HasNoChildren) "/" "Archive"',
    )
    assert flagged["Archive"] == "archive"
    assert roles(
        imap_parts,
        r'(\HasNoChildren \Sent) "/" "Sent Items"',
        r'(\HasNoChildren) "/" "Sent"',
    ) == {"Sent": None, "Sent Items": "sent"}


def test_the_folders_below_one_that_cannot_be_opened_are_listed(
    imap_parts: SimpleNamespace,
) -> None:
    server = Listing(
        r'(\HasNoChildren) "/" "INBOX"',
        r'(\HasChildren \Noselect) "/" "[Gmail]"',
        r'(\HasNoChildren \Sent) "/" "[Gmail]/Sent Mail"',
        r'(\HasNoChildren \Trash) "/" "[Gmail]/Trash"',
        r'(\HasNoChildren \All) "/" "[Gmail]/All Mail"',
        r'(\HasNoChildren \Flagged) "/" "[Gmail]/Starred"',
        r'(\HasChildren \Noselect) "/" "Clients"',
        r'(\HasNoChildren) "/" "Clients/Harbor"',
    )
    assert chosen(imap_parts, server) == {
        "Clients/Harbor": None,
        "INBOX": "inbox",
        "[Gmail]/Sent Mail": "sent",
    }


def test_a_path_leaves_the_personal_prefix_out_and_names_are_decoded(
    imap_parts: SimpleNamespace,
) -> None:
    server = Listing(
        r'(\HasChildren) "." "INBOX"',
        r'(\HasNoChildren) "." "INBOX.Projekte"',
        r'(\HasNoChildren) "." "INBOX.Gel&APY-scht"',
        r'(\HasNoChildren) "." "INBOX.a/b"',
        prefix="INBOX.",
    )
    folders = imap_parts.imap.ImapSource(server).folders()
    assert [(f.id, f.path, f.role, f.total) for f in folders] == [
        ("INBOX.a/b", "a-b", None, 3),
        ("INBOX.Gel&APY-scht", "Gelöscht", "trash", 3),
        ("INBOX", "INBOX", "inbox", 3),
        ("INBOX.Projekte", "Projekte", None, 3),
    ]


class Mailbox:
    """A server with three messages in each folder, of the UIDVALIDITY
    ``validity``. It refuses anything but reading, and records each
    command."""

    def __init__(self, validity: bytes = b"7") -> None:
        self.validity = validity
        self.asked: list[tuple[str, ...]] = []

    def select(self, name: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        assert readonly, "a folder of the source is opened with EXAMINE alone"
        self.asked.append(("EXAMINE", name))
        return "OK", [b"3"]

    def response(self, code: str) -> tuple[str, list[bytes]]:
        return code, [self.validity]

    def uid(self, command: str, *args: str) -> tuple[str, list[object]]:
        self.asked.append((command, *args))
        if command == "SEARCH":
            return "OK", [b"5 6 9"]
        assert command == "FETCH"
        if args[1] == "(UID FLAGS INTERNALDATE)":
            flags = (b"\\Seen \\Answered $Forwarded", b"", b"\\Flagged")
            line = b'%d (UID %d FLAGS (%s) INTERNALDATE "0%d-Dec-2026 10:00:00 +0000")'
            return "OK", [
                line % (n, uid, flags[n - 1], n) for n, uid in ((1, 5), (2, 6), (3, 9))
            ]
        assert args[1] == "(BODY.PEEK[])", "a message is read without \\Seen"
        return "OK", [(f"1 (UID {args[0]} BODY[] {{4}}".encode(), b"mail"), b")"]


def test_the_messages_of_a_folder_keep_their_date_and_flags(
    imap_parts: SimpleNamespace,
) -> None:
    server = Mailbox()
    source = imap_parts.imap.ImapSource(server)
    box = imap_parts.source.SourceFolder("Projekte", "Projekte", None, 3)

    found = list(source.messages(box, date(2026, 11, 1)))

    assert [(m.id, m.flags) for m in found] == [
        ("7:5", ("\\Seen", "\\Answered")),
        ("7:6", ()),
        ("7:9", ("\\Flagged",)),
    ]
    assert found[0].received == datetime(2026, 12, 1, 10, tzinfo=UTC).timestamp()
    assert server.asked[:2] == [
        ("EXAMINE", '"Projekte"'),
        ("SEARCH", "SINCE", "01-Nov-2026"),
    ]
    list(source.messages(box, None))
    assert ("SEARCH", "ALL") in server.asked


def test_a_message_comes_as_it_came_while_its_folder_keeps_its_uids(
    imap_parts: SimpleNamespace,
) -> None:
    box = imap_parts.source.SourceFolder("INBOX", "INBOX", "inbox", 3)
    listed = list(imap_parts.imap.ImapSource(Mailbox()).messages(box, None))

    same = Mailbox()
    assert imap_parts.imap.ImapSource(same).raw(listed[0]) == b"mail"
    assert same.asked == [("EXAMINE", '"INBOX"'), ("FETCH", "5", "(BODY.PEEK[])")]

    changed = Mailbox(validity=b"8")
    assert imap_parts.imap.ImapSource(changed).raw(listed[0]) is None
    assert changed.asked == [("EXAMINE", '"INBOX"')]


def test_a_day_of_search_is_written_in_english_whatever_the_locale(
    imap_parts: SimpleNamespace,
) -> None:
    assert imap_parts.imap.since_day(date(2026, 3, 5)) == "05-Mar-2026"
    assert imap_parts.imap.since_day(date(2026, 12, 24)) == "24-Dec-2026"
