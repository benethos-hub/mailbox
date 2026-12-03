"""``live/mailbox-agents/clone.py``, the copy of a mailbox into the live
setup: which folders it copies, and what it reads from a settings file.
No mail server: the server's answers are written out here."""

from __future__ import annotations

from collections.abc import Iterator
from types import ModuleType

import pytest

from .agents_helpers import live_script


@pytest.fixture(scope="module")
def clone() -> Iterator[ModuleType]:
    with live_script("clone") as module:
        yield module


class Listing:
    """A server that answers LIST with ``lines`` and has no namespace."""

    def __init__(self, *lines: str) -> None:
        self.lines = [line.encode() for line in lines]

    def list(self) -> tuple[str, list[bytes]]:
        return "OK", self.lines

    def namespace(self) -> tuple[str, list[bytes]]:
        return "OK", [b'(("" "/")) NIL NIL']


def test_the_folders_below_trash_junk_and_the_archive_stay_out(
    clone: ModuleType,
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
        r'(\HasChildren) "/" "Projects"',
        r'(\HasNoChildren) "/" "Projects/Archive-notes"',
        r'(\HasNoChildren) "/" "Trashcan"',
    )
    found = {f.name: f.path for f in clone.source_folders(server, "Sent")}
    assert found == {
        "INBOX": "INBOX",
        "Sent": "Sent",
        "Projects": "Projects",
        "Projects/Archive-notes": "Projects/Archive-notes",
        "Trashcan": "Trashcan",
    }


def test_the_folders_below_one_that_cannot_be_opened_are_copied(
    clone: ModuleType,
) -> None:
    server = Listing(
        r'(\HasNoChildren) "/" "INBOX"',
        r'(\HasChildren \Noselect) "/" "[Gmail]"',
        r'(\HasNoChildren \Sent) "/" "[Gmail]/Sent Mail"',
        r'(\HasNoChildren \Trash) "/" "[Gmail]/Trash"',
        r'(\HasChildren \Noselect) "/" "Clients"',
        r'(\HasNoChildren) "/" "Clients/Harbor"',
    )
    found = {f.name: f.path for f in clone.source_folders(server, "Sent")}
    assert found == {
        "INBOX": "INBOX",
        "[Gmail]/Sent Mail": "Sent",
        "Clients/Harbor": "Clients/Harbor",
    }
