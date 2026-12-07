"""``live/mailbox-agents/clone.py``, the copy of a mailbox read through a
mailbox service: which folders it takes, the token it accepts, the
answers it waits out, the pages it reads, the list of folders and the
days back. The copy itself and the target: test_live_clone_copy.py.
No service: its answers are written out here."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from benethos_mailbox_client import ApiError, Folder, Page

from .agents_helpers import clone_script


@pytest.fixture(scope="module")
def clone() -> Iterator[ModuleType]:
    with clone_script() as module:
        yield module


@pytest.fixture(scope="module")
def clone_source(clone: ModuleType) -> ModuleType:
    """Taken while the script is loaded, as the parts leave sys.modules
    with it."""
    return sys.modules["agents_common.clone_source"]


def folder(
    folder_id: str, name: str, role: str | None = None, parent: str | None = None
) -> Folder:
    return Folder(folder_id, name, role, None, None, parent_id=parent)


ACCOUNT = [
    folder("in", "INBOX", "inbox"),
    folder("sent", "Sent", "sent"),
    folder("trash", "Trash", "trash"),
    folder("old", "Old", parent="trash"),
    folder("arch", "Archive", "archive"),
    folder("y25", "2025", parent="arch"),
    folder("junk", "Spam", "junk"),
    folder("drafts", "Drafts", "drafts"),
    folder("all", "All Mail", "all"),
    folder("proj", "Projects"),
    folder("harbor", "Harbor", parent="proj"),
    folder("notes", "Archive-notes", parent="proj"),
    folder("slash", "a/b"),
]


def taken(clone_source: ModuleType, only: list[str], skip: list[str]) -> list[str]:
    folders = clone_source.source_folders(ACCOUNT)
    return [f.path for f in clone_source.chosen_folders(folders, only, skip)]


def test_a_copy_takes_the_inbox_sent_mail_and_the_folders_without_a_role(
    clone_source: ModuleType,
) -> None:
    assert taken(clone_source, [], []) == [
        "a-b",
        "INBOX",
        "Projects",
        "Projects/Archive-notes",
        "Projects/Harbor",
        "Sent",
    ]


def test_a_folder_named_is_taken_with_those_below_whatever_its_role(
    clone_source: ModuleType,
) -> None:
    assert taken(clone_source, ["archive", "projects/harbor"], []) == [
        "Archive",
        "Archive/2025",
        "Projects/Harbor",
    ]


def test_a_folder_skipped_stays_out_with_those_below(
    clone_source: ModuleType,
) -> None:
    assert taken(clone_source, [], ["Projects"]) == ["a-b", "INBOX", "Sent"]
    assert taken(clone_source, ["Archive"], ["Archive/2025"]) == ["Archive"]


def test_the_inbox_and_sent_mail_go_to_the_folders_of_the_copy(
    clone_source: ModuleType,
) -> None:
    by_path = {f.path: f for f in clone_source.source_folders(ACCOUNT)}
    assert clone_source.copy_path(by_path["INBOX"], "Sent Items") == "INBOX"
    assert clone_source.copy_path(by_path["Sent"], "Sent Items") == "Sent Items"
    assert clone_source.copy_path(by_path["Projects/Harbor"], "S") == "Projects/Harbor"


def test_a_message_keeps_read_flagged_and_answered_alone(
    clone_source: ModuleType,
) -> None:
    flags = clone_source.flags_of(False, True, ["$Answered", "$forwarded", "own"])
    assert flags == ("\\Seen", "\\Flagged", "\\Answered")
    assert clone_source.flags_of(True, False, []) == ()


class Rights:
    """A service that names the token's rights."""

    def __init__(self, account: set[str], service: set[str] = frozenset()) -> None:
        self.account = account
        self.service = service

    def get_me(self) -> SimpleNamespace:
        return SimpleNamespace(
            operations=frozenset(self.service),
            accounts=[SimpleNamespace(id="acc", operations=frozenset(self.account))],
        )

    def list_permissions(self) -> SimpleNamespace:
        groups = {"mail.read": ("list_messages", "get_message_raw", "list_folders")}
        return SimpleNamespace(groups=groups)


def test_a_token_that_only_reads_the_account_is_taken(
    clone_source: ModuleType,
) -> None:
    clone_source.read_only(Rights({"list_messages", "get_message_raw"}), "acc")


@pytest.mark.parametrize(
    ("rights", "account_id"),
    [
        (Rights({"list_messages", "delete_message"}), "acc"),
        (Rights({"list_messages"}, {"manage_users"}), "acc"),
        (Rights({"list_messages"}), "another"),
    ],
    ids=["writes", "a right of the service", "another account"],
)
def test_a_token_that_may_do_more_or_misses_the_account_is_refused(
    clone_source: ModuleType, rights: Rights, account_id: str
) -> None:
    with pytest.raises(clone_source.RefusedError):
        clone_source.read_only(rights, account_id)


def test_a_missing_source_file_names_what_it_needs(
    clone_source: ModuleType, tmp_path: Path
) -> None:
    with pytest.raises(SystemExit, match="SERVICE_URL, SERVICE_TOKEN, ACCOUNT_ID"):
        clone_source.open_source(tmp_path / "source.env")
    (tmp_path / "source.env").write_text("SERVICE_URL=http://127.0.0.1:1\n", "utf-8")
    with pytest.raises(SystemExit, match="lacks SERVICE_TOKEN, ACCOUNT_ID"):
        clone_source.open_source(tmp_path / "source.env")


def test_a_busy_answer_is_waited_out_a_refusal_ends_at_once(
    clone_source: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    pauses: list[float] = []
    monkeypatch.setattr(clone_source.time, "sleep", pauses.append)
    answers = [ApiError(429, "rate_limited", "", 7), ApiError(502, "x", "")]

    def busy() -> str:
        if answers:
            raise answers.pop(0)
        return "done"

    assert clone_source.patiently(busy) == "done"
    assert pauses == [7, 15]

    def forbidden() -> str:
        raise ApiError(403, "forbidden", "")

    with pytest.raises(clone_source.RefusedError):
        clone_source.patiently(forbidden)

    def gone() -> bytes:
        raise ApiError(404, "not_found", "")

    box = clone_source.SourceFolder("f", "F", None, 1)
    found = clone_source.Found(box, "m", None, ())
    client = SimpleNamespace(get_message_raw=lambda *_: gone())
    assert clone_source.raw(client, "acc", found) is None
    assert pauses == [7, 15]


class Listing:
    """A source whose folder holds ``count`` messages, a page of two at a
    time, and records what it was asked."""

    def __init__(self, count: int) -> None:
        self.count = count
        self.asked: list[tuple[object, object]] = []

    def list_messages(self, _: str, **asked: object) -> Page:
        cursor = asked["cursor"]
        self.asked.append((asked["after"], cursor))
        start = int(str(cursor or 0))
        items = [
            SimpleNamespace(
                id=f"m{n}",
                received=datetime(2026, 12, 1, tzinfo=UTC),
                unread=n % 2 == 0,
                starred=False,
                keywords=[],
            )
            for n in range(start, min(start + 2, self.count))
        ]
        more = start + 2 < self.count
        return Page(items, str(start + 2) if more else None)  # type: ignore[arg-type]


def test_the_messages_of_a_folder_are_read_page_by_page(
    clone_source: ModuleType,
) -> None:
    source = Listing(5)
    since = datetime(2026, 11, 1).date()
    box = clone_source.SourceFolder("f", "F", None, 5)
    found = list(clone_source.messages(source, "acc", box, since))
    assert [m.id for m in found] == ["m0", "m1", "m2", "m3", "m4"]
    assert found[0].flags == () and found[1].flags == ("\\Seen",)
    day = "2026-11-01"
    assert source.asked == [(day, None), (day, "2"), (day, "4")]
    list(clone_source.messages(source, "acc", box, None))
    assert source.asked[-1][0] is None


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
    clone_source: ModuleType, tmp_path: Path, written: str, read: str
) -> None:
    path = tmp_path / "source.env"
    path.write_text(f"KEY={written}\n", encoding="utf-8")
    assert clone_source.read_env_file(path) == {"KEY": read}


class Folders:
    """A source that lists the folders of ``ACCOUNT``, closed by ``with``."""

    def __enter__(self) -> Folders:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def list_folders(self, _: str) -> list[Folder]:
        return ACCOUNT


def test_the_folder_list_goes_to_a_file_and_the_screen_shows_counts(
    clone: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(clone, "open_source", lambda _: (Folders(), "acc"))
    copy = clone.Copy("mirror", tmp_path)

    clone.list_folders(copy, [], ["Projects/Harbor"])

    assert capsys.readouterr().out == (
        "clone: 13 folders, 5 taken, listed in folders.txt\n"
    )
    rows = (tmp_path / "folders.txt").read_text("utf-8").splitlines()
    assert rows[0] == "path\trole\tmessages\tcopy"
    assert "Projects/Harbor\t-\t?\tleft out" in rows
    assert "INBOX\tinbox\t?\ttaken" in rows


def test_days_are_a_number_or_all(clone: ModuleType) -> None:
    assert clone.days_back("7") == 7
    assert clone.days_back("all") is None
    for wrong in ("0", "-3", "some"):
        with pytest.raises(Exception, match="1 or more, or all"):
            clone.days_back(wrong)
