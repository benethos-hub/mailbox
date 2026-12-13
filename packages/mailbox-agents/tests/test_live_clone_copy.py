"""``live/mailbox-agents/clone.py``, the copy itself and where it goes:
the record that lets a later run go on, the copy over several
connections, the target it reads, an account it did not make, and what
--remove finds of a copy made half way and leaves behind. No source and
no mail server: their answers are written out here."""

from __future__ import annotations

import imaplib
import ssl
import sys
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from .agents_helpers import ROOT, clone_script


@pytest.fixture(scope="module")
def parts() -> Iterator[SimpleNamespace]:
    """The script and its parts: ``source``, ``copy`` and ``target``."""
    with clone_script() as module:
        yield SimpleNamespace(
            script=module,
            source=sys.modules["agents_common.clone_source"],
            copy=sys.modules["agents_common.clone_copy"],
            target=sys.modules["agents_common.clone_target"],
        )


def test_the_record_keeps_what_was_copied_for_a_later_run(
    parts: SimpleNamespace, tmp_path: Path
) -> None:
    found = parts.source.Found
    box = parts.source.SourceFolder("f1", "F", None, 2)
    first = found(box, "m1", None, ())
    record = parts.copy.Record(tmp_path / "copied.txt")
    record.add(first)

    again = parts.copy.Record(tmp_path / "copied.txt")
    assert first in again
    assert found(box, "m2", None, ()) not in again
    other = parts.source.SourceFolder("f2", "G", None, 1)
    assert found(other, "m1", None, ()) not in again


def test_a_line_of_progress_names_the_share_the_pace_and_the_rest(
    parts: SimpleNamespace,
) -> None:
    assert parts.copy.progress(100, 400, 20.0) == (
        "clone: 100 of 400 messages, 25 %, 5.0 a second, about 1 min left"
    )


class Copy:
    """The copy: records each APPEND, from every connection."""

    def __init__(self) -> None:
        self.appended: list[tuple[str, str | None, str | None]] = []
        self.lock = threading.Lock()
        self.opened = 0

    def connection(self) -> Copy:
        with self.lock:
            self.opened += 1
        return self

    def append(
        self, path: str, flags: str | None, when: str | None, _: bytes
    ) -> tuple[str, list[bytes]]:
        with self.lock:
            self.appended.append((path, flags, when))
        return "OK", [b""]

    def logout(self) -> None:
        pass


def test_the_copy_goes_over_several_connections_and_counts_what_it_missed(
    parts: SimpleNamespace, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    box = parts.source.SourceFolder("f", "Tom & Jerry", None, None)
    when = datetime(2026, 12, 1, 10, tzinfo=UTC).timestamp()
    todo = [
        (parts.source.Found(box, f"m{n}", when, ("\\Seen",)), "Tom & Jerry")
        for n in range(150)
    ]

    def raw(found: object) -> bytes | None:
        return None if found.id == "m7" else b"mail"

    source = SimpleNamespace(raw=raw, close=lambda: None)
    copy = Copy()

    counts = parts.copy.copy_all(
        todo,
        source=lambda: source,
        target=copy.connection,
        record=parts.copy.Record(tmp_path / "copied.txt"),
        connections=3,
    )

    assert (counts.copied, counts.missed) == (149, 1)
    assert copy.opened == 3
    assert len(copy.appended) == 149
    path, flags, date_time = copy.appended[0]
    assert (path, flags) == ('"Tom &- Jerry"', "(\\Seen)")
    assert date_time == imaplib.Time2Internaldate(when)
    assert len((tmp_path / "copied.txt").read_text("utf-8").splitlines()) == 149
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(",")[0] for line in lines] == [
        "clone: 100 of 150 messages",
        "clone: 150 of 150 messages",
    ]


def test_a_message_the_copy_refuses_is_counted_and_the_rest_copied(
    parts: SimpleNamespace, tmp_path: Path
) -> None:
    box = parts.source.SourceFolder("f", "F", None, None)
    todo = [(parts.source.Found(box, f"m{n}", None, ()), "F") for n in range(50)]
    source = SimpleNamespace(raw=lambda found: found.id.encode(), close=lambda: None)

    def append(*given: object) -> tuple[str, list[bytes]]:
        return ("NO" if given[-1] == b"m7" else "OK"), [b""]

    target = SimpleNamespace(append=append, logout=lambda: None)

    counts = parts.copy.copy_all(
        todo,
        source=lambda: source,
        target=lambda: target,
        record=parts.copy.Record(tmp_path / "copied.txt"),
        connections=2,
    )

    assert (counts.copied, counts.refused, counts.missed) == (49, 1, 0)
    recorded = (tmp_path / "copied.txt").read_text("utf-8").splitlines()
    assert len(recorded) == 49 and "f m7" not in recorded


def test_a_copy_that_refuses_everything_stops_every_connection(
    parts: SimpleNamespace, tmp_path: Path
) -> None:
    box = parts.source.SourceFolder("f", "F", None, None)
    todo = [(parts.source.Found(box, f"m{n}", None, ()), "F") for n in range(50)]
    source = SimpleNamespace(raw=lambda _: b"mail", close=lambda: None)
    asked: list[object] = []

    def refuse(*given: object) -> tuple[str, list[bytes]]:
        asked.append(given)
        return "NO", [b""]

    refusing = SimpleNamespace(append=refuse, logout=lambda: None)

    with pytest.raises(RuntimeError, match="refused 20 messages in a row"):
        parts.copy.copy_all(
            todo,
            source=lambda: source,
            target=lambda: refusing,
            record=parts.copy.Record(tmp_path / "copied.txt"),
            connections=1,
        )
    assert not (tmp_path / "copied.txt").exists()
    assert len(asked) == 20


def test_without_a_target_file_the_copy_goes_to_the_live_setup(
    parts: SimpleNamespace,
) -> None:
    live = ROOT / "containers" / "live" / "mailbox-agents"
    target = parts.target.load_target(None)
    assert target.folder == live / "secrets" / "clone"
    assert target.ca == live / "secrets" / "tls" / "ca.pem"
    assert (target.imaps_port, target.domain) == (38993, "agents.test")


def test_a_target_file_counts_its_paths_from_its_folder(
    parts: SimpleNamespace, tmp_path: Path
) -> None:
    (tmp_path / "target.env").write_text(
        "CLONE_DIR=copies\nSTALWART_CA=\nDOMAIN=mirror.test\nAGENT_ENV=\n",
        encoding="utf-8",
    )
    target = parts.target.load_target(tmp_path / "target.env")
    assert target.folder == tmp_path.resolve() / "copies"
    assert target.ca is None and target.agent_env is None
    assert target.domain == "mirror.test"
    assert target.service_admin == tmp_path.resolve() / "secrets" / "service-admin"

    (tmp_path / "wrong.env").write_text("STALWART=x\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="unknown keys: STALWART"):
        parts.target.load_target(tmp_path / "wrong.env")


@pytest.mark.parametrize("key", ["SERVICE_URL", "STALWART_URL"])
def test_a_target_elsewhere_over_plain_http_is_refused(
    parts: SimpleNamespace, tmp_path: Path, key: str
) -> None:
    path = tmp_path / "target.env"
    path.write_text(f"{key}=http://192.0.2.1:8080\n", encoding="utf-8")
    with pytest.raises(SystemExit, match=f"{key} names a host elsewhere over http"):
        parts.target.load_target(path)
    path.write_text(f"{key}=https://192.0.2.1:8080\n", encoding="utf-8")
    assert parts.target.load_target(path)


def test_the_ca_of_the_target_is_trusted_for_its_stalwart(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``STALWART_CA``: for JMAP and the wait as for the copy, a target
    elsewhere answers over https alone."""
    (tmp_path / "ca.pem").write_text("", encoding="utf-8")
    (tmp_path / "target.env").write_text("STALWART_CA=ca.pem\n", encoding="utf-8")
    target = parts.target.load_target(tmp_path / "target.env")
    trusted = object()
    used: list[object] = []

    class Answer:
        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self, *_: object) -> bytes:
            return b'{"methodResponses": []}'

    def urlopen(_: object, timeout: float, context: object = None) -> Answer:
        used.append(context)
        return Answer()

    monkeypatch.setattr(parts.target, "test_ca_context", lambda path: trusted)
    monkeypatch.setattr(parts.target, "name_and_password", lambda _: ("a", "p"))
    monkeypatch.setattr(parts.target.urllib.request, "urlopen", urlopen)

    parts.target.jmap(target, ["x:Account/get", {"ids": None}, "a"])
    parts.script.wait_for_target(target)

    assert used == [trusted, None, trusted]


def test_the_wait_ends_at_once_where_tls_fails(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    def urlopen(*_: object, **__: object) -> None:
        raise parts.script.urllib.error.URLError(ssl.SSLError("verify failed"))

    monkeypatch.setattr(parts.script.urllib.request, "urlopen", urlopen)
    with pytest.raises(SystemExit, match="TLS"):
        parts.script.wait_for("https://stalwart.example:8443/jmap/session")


def test_an_account_in_stalwart_the_script_did_not_make_is_not_taken_over(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    script = parts.script
    target = parts.target.load_target(None)
    copy = parts.target.Copy("mirror", tmp_path)
    monkeypatch.setattr(script, "stalwart_account", lambda *_: "id-1")
    with pytest.raises(SystemExit, match="did not make, choose another --name"):
        script.ensure_account(target, copy)

    made: list[str] = []

    def make(*given: str) -> str:
        made.append(given[2])
        return "id-2"

    parts.target.note_made(copy, password="kept")
    monkeypatch.setattr(script, "stalwart_account", lambda *_: None)
    monkeypatch.setattr(script, "make_stalwart_account", make)
    assert script.ensure_account(target, copy) == "kept"
    assert made == ["kept"]
    assert parts.target.made_of(copy)["stalwart"] == "id-2"


def _destroyed(parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The ids Stalwart is told to destroy, where it lists ``acc-agents``
    by the name ``agents`` and ``acc-noted`` by another."""
    destroyed: list[str] = []
    listed = [{"id": "acc-agents", "name": "agents"}, {"id": "acc-noted", "name": "x"}]

    def jmap(_: object, *calls: list[object]) -> list[object]:
        method, arguments, _tag = calls[0]
        if method == "x:Account/get":
            return [(method, {"list": listed}, "a")]
        destroyed.extend(arguments["destroy"])  # type: ignore[index]
        return []

    monkeypatch.setattr(parts.target, "jmap", jmap)
    return destroyed


def test_remove_destroys_no_account_of_the_name_the_script_did_not_make(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    destroyed = _destroyed(parts, monkeypatch)
    target = parts.target.load_target(None)
    copy = parts.target.Copy("agents", tmp_path / "copies" / "agents")
    copy.folder.mkdir(parents=True)

    parts.target.remove(target, copy)

    assert destroyed == []
    assert not copy.folder.exists()


@pytest.mark.parametrize(
    ("made", "gone"),
    [({"stalwart": "acc-noted"}, ["acc-noted"]), ({"password": "p"}, ["acc-agents"])],
    ids=["the id noted", "a copy noted before the id"],
)
def test_remove_destroys_the_account_the_script_made(
    parts: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    made: dict[str, str],
    gone: list[str],
) -> None:
    destroyed = _destroyed(parts, monkeypatch)
    target = parts.target.load_target(None)
    copy = parts.target.Copy("agents", tmp_path / "copies" / "agents")
    copy.folder.mkdir(parents=True)
    parts.target.note_made(copy, **made)

    parts.target.remove(target, copy)

    assert destroyed == gone


def test_remove_takes_an_account_gone_from_stalwart_as_removed(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A later --remove, after one cut off, or a Stalwart made anew."""
    destroyed = _destroyed(parts, monkeypatch)
    target = parts.target.load_target(None)
    copy = parts.target.Copy("agents", tmp_path / "copies" / "agents")
    copy.folder.mkdir(parents=True)
    parts.target.note_made(copy, stalwart="acc-gone")

    parts.target.remove(target, copy)

    assert destroyed == []
    assert not copy.folder.exists()


class FakeAdmin:
    """The administrator of the service: makes an account and a token,
    deletes what it is told, and records each in ``done``."""

    def __init__(self) -> None:
        self.done: list[tuple[str, str]] = []

    def __enter__(self) -> FakeAdmin:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def create_account(self, *_: object, **__: object) -> SimpleNamespace:
        self.done.append(("made", "account-1"))
        return SimpleNamespace(id="account-1")

    def create_token(self, user_id: str, name: str) -> SimpleNamespace:
        self.done.append(("token", user_id))
        return SimpleNamespace(secret=SimpleNamespace(get_secret_value=lambda: "new"))

    def delete_user(self, made_id: str) -> None:
        self.done.append(("user", made_id))

    def delete_account(self, made_id: str) -> None:
        self.done.append(("account", made_id))


def test_an_account_whose_user_failed_is_removed_with_remove(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    admin = FakeAdmin()

    def no_user(*_: object, **__: object) -> object:
        raise RuntimeError("the user could not be made")

    target = parts.target.load_target(None)
    copy = parts.target.Copy("mirror", tmp_path / "copies" / "mirror")
    copy.folder.mkdir(parents=True)
    monkeypatch.setattr(parts.target, "Admin", lambda *_: admin)
    monkeypatch.setattr(parts.target, "made_user", no_user)
    monkeypatch.setattr(parts.target, "stalwart_account", lambda *_: None)

    with pytest.raises(RuntimeError):
        parts.target.connect(target, copy, "a password")
    assert parts.target.made_of(copy) == {"account": "account-1"}

    parts.target.remove(target, copy)
    assert admin.done == [("made", "account-1"), ("account", "account-1")]
    assert not (tmp_path / "copies").exists()


@pytest.mark.parametrize(
    ("made", "calls", "token"),
    [
        ({"account": "acc-old"}, [("user", "acc-old")], "user-token"),
        ({"account": "acc-old", "user": "usr-old"}, [("token", "usr-old")], "new"),
    ],
    ids=["the user missing", "the settings missing"],
)
def test_a_connect_cut_off_is_taken_up_where_it_stopped(
    parts: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    made: dict[str, str],
    calls: list[tuple[str, str]],
    token: str,
) -> None:
    admin = FakeAdmin()

    def user(_: object, accounts: list[str], *__: object, **___: object) -> object:
        admin.done.append(("user", accounts[0]))
        return SimpleNamespace(user_id="usr-new", token="user-token")

    target = parts.target.load_target(None)
    copy = parts.target.Copy("mirror", tmp_path / "mirror")
    copy.folder.mkdir()
    parts.target.note_made(copy, **made)
    monkeypatch.setattr(parts.target, "Admin", lambda *_: admin)
    monkeypatch.setattr(parts.target, "made_user", user)
    assert not parts.target.connected(copy)

    parts.target.connect(target, copy, "a password")

    assert admin.done == calls
    settings = copy.settings.read_text("utf-8")
    assert f"MAILBOX_AGENTS_SERVICE_TOKEN={token}" in settings
    assert "MAILBOX_AGENTS_ACCOUNTS=acc-old" in settings
    assert parts.target.connected(copy)


def test_the_folder_of_the_copies_stays_while_another_copy_is_in_it(
    parts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = parts.target.load_target(None)
    copy = parts.target.Copy("mirror", tmp_path / "copies" / "mirror")
    copy.folder.mkdir(parents=True)
    (tmp_path / "copies" / "other").mkdir()
    monkeypatch.setattr(parts.target, "stalwart_account", lambda *_: None)

    parts.target.remove(target, copy)

    assert not copy.folder.exists()
    assert (tmp_path / "copies" / "other").is_dir()
