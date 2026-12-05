"""``live/mailbox-agents/clone.py``, the copy of a mailbox into the live
setup: which folders it copies, what it reads from a settings file, and
what --remove finds of a copy made half way.
No mail server: the server's answers are written out here."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from .agents_helpers import ROOT, live_script

LIVE = ROOT / "live"


def _stand_in(*_: object, **__: object) -> object:
    raise AssertionError("the administration of the service is not reached here")


@pytest.fixture(scope="module")
def clone() -> Iterator[ModuleType]:
    """The script, also where the agents alone are installed, as in the
    jobs of the lowest versions: live/ on the path for its common/, and
    common.admin, which needs the service, a stand-in the tests replace
    where they reach it."""
    modules = set(sys.modules)
    admin = ModuleType("common.admin")
    admin.made_user = admin.ui_sign_in = admin.ui_token = _stand_in  # type: ignore[attr-defined]
    before = sys.modules.get("common.admin")
    sys.path.insert(0, str(LIVE))
    sys.modules["common.admin"] = admin
    try:
        with live_script("clone") as module:
            yield module
    finally:
        sys.path.remove(str(LIVE))
        for key in set(sys.modules) - modules:
            if key == "common" or key.startswith("common."):
                del sys.modules[key]
        if before is None:
            sys.modules.pop("common.admin", None)
        else:
            sys.modules["common.admin"] = before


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


class FakeAdmin:
    """The administrator of the service: makes an account, deletes what it
    is told, and records it."""

    def __init__(self) -> None:
        self.deleted: list[tuple[str, str]] = []

    def __enter__(self) -> FakeAdmin:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def create_account(self, *_: object, **__: object) -> SimpleNamespace:
        return SimpleNamespace(id="account-1")

    def delete_user(self, made_id: str) -> None:
        self.deleted.append(("user", made_id))

    def delete_account(self, made_id: str) -> None:
        self.deleted.append(("account", made_id))


def test_an_account_whose_user_failed_is_removed_with_remove(
    clone: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    admin = FakeAdmin()

    def no_user(*_: object, **__: object) -> object:
        raise RuntimeError("the user could not be made")

    folder = tmp_path / "clone"
    folder.mkdir()
    monkeypatch.setattr(clone, "Admin", lambda: admin)
    monkeypatch.setattr(clone, "made_user", no_user)
    monkeypatch.setattr(clone, "LIVE", tmp_path)
    monkeypatch.setattr(clone, "CLONE", folder)
    monkeypatch.setattr(clone, "MADE", folder / "made.json")
    monkeypatch.setattr(clone, "wait_for", lambda *_: None)
    monkeypatch.setattr(clone, "stalwart_account", lambda: None)

    with pytest.raises(RuntimeError):
        clone.connect("a password")
    assert json.loads((folder / "made.json").read_text("utf-8")) == {
        "account": "account-1"
    }

    clone.remove()
    assert admin.deleted == [("account", "account-1")]
    assert not folder.exists()


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ('"pass"', "pass"),
        ("'pass'", "pass"),
        ('pa"ss"', 'pa"ss"'),
        ('"pass', '"pass'),
        ("\"pass'", "\"pass'"),
        ('  "a b"  ', "a b"),
        ('""', ""),
    ],
)
def test_a_value_loses_one_pair_of_quotes_around_it(
    clone: ModuleType, tmp_path: Path, written: str, read: str
) -> None:
    path = tmp_path / "agent.env"
    path.write_text(f"KEY={written}\n", encoding="utf-8")
    assert clone.read_env_file(path) == {"KEY": read}


def test_a_line_of_progress_names_the_share_the_pace_and_the_rest(
    clone: ModuleType,
) -> None:
    assert clone.progress(100, 400, 20.0) == (
        "clone: 100 of 400 messages, 25 %, 5.0 a second, about 1 min left"
    )


class Source:
    """A source with ``counts`` messages per folder, opened read-only."""

    def __init__(self, counts: dict[str, int]) -> None:
        self.counts = counts
        self.selected = ""

    def select(self, name: str, readonly: bool) -> tuple[str, list[bytes]]:
        assert readonly
        self.selected = name.strip('"')
        return "OK", [b""]

    def uid(self, command: str, *args: str) -> tuple[str, list[object]]:
        if command == "SEARCH":
            uids = range(1, self.counts[self.selected] + 1)
            return "OK", [b" ".join(str(uid).encode() for uid in uids)]
        items = r'FLAGS (\Seen) INTERNALDATE "01-Dec-2026 10:00:00 +0000"'
        found: list[object] = [
            (f"{uid} (UID {uid} {items} BODY[] {{4}}".encode(), b"mail")
            for uid in args[0].split(",")
        ]
        return "OK", [*found, b")"]

    def logout(self) -> None:
        pass


class Copy:
    """The copy: records each APPEND."""

    def __init__(self) -> None:
        self.appended: list[tuple[str, str | None]] = []

    def append(
        self, path: str, flags: str | None, when: str | None, message: bytes
    ) -> tuple[str, list[bytes]]:
        self.appended.append((path, flags))
        return "OK", [b""]

    def logout(self) -> None:
        pass


def test_the_copy_counts_first_then_names_its_progress(
    clone: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    copy = Copy()
    folders = [clone.Folder("INBOX", "INBOX"), clone.Folder("Sent", "Sent")]
    monkeypatch.setattr(
        clone, "open_source", lambda: Source({"INBOX": 150, "Sent": 60})
    )
    monkeypatch.setattr(clone, "open_copy", lambda _: copy)
    monkeypatch.setattr(clone, "listed", lambda _: [])
    monkeypatch.setattr(clone, "source_folders", lambda *_: folders)
    monkeypatch.setattr(clone, "make_folders", lambda *_: None)

    clone.copy_mail("a password", 30)

    lines = capsys.readouterr().out.splitlines()
    assert lines[:3] == [
        "clone: folder 1 of 2: 150 messages",
        "clone: folder 2 of 2: 60 messages",
        "clone: 210 messages of the last 30 days to copy",
    ]
    assert [line.split(",")[:2] for line in lines[3:6]] == [
        ["clone: 100 of 210 messages", " 47 %"],
        ["clone: 200 of 210 messages", " 95 %"],
        ["clone: 210 of 210 messages", " 100 %"],
    ]
    assert lines[6:] == ["clone: 210 messages of the last 30 days copied"]
    assert len(copy.appended) == 210
    assert copy.appended[0] == ('"INBOX"', r"(\Seen)")
    assert copy.appended[-1] == ('"Sent"', r"(\Seen)")
