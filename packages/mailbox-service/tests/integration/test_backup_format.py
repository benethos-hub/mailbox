"""The backup file: broken and altered files, the schema, version 2 in
blocks, version 1 read."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_common.storage import database as stored_database
from benethos_mailbox_common.storage import export
from benethos_mailbox_common.storage.export import Sink
from benethos_mailbox_common.storage.tables import Fixed
from benethos_mailbox_service.data.backup import (
    MAGIC,
    MAGIC_1,
    MAGIC_3,
    BackupError,
    Manifest,
    blocks,
    create_backup,
    read_backup,
    restore_backup,
    verify_backup,
    write_backup,
)
from benethos_mailbox_service.data.secrets import (
    cipher,
)
from benethos_mailbox_service.data.storage import (
    SCHEMA_VERSION,
    Database,
    Records,
    inspect_file,
)

from ..schema_helpers import at_schema, seed_25


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"hello", "not a backup"),
        (MAGIC + b"no newline", "truncated"),
        (MAGIC + b"{not json}\n", "unreadable manifest"),
        (
            MAGIC_3 + b'{"service_version": "1", "schema_version": "27",'
            b' "created_at": "now", "sha256": "x", "rows": {}}\n',
            "unreadable manifest",
        ),
        (
            MAGIC_3 + b'{"service_version": "1", "schema_version": 26,'
            b' "created_at": "now", "sha256": "x", "rows": []}\n',
            "unreadable manifest",
        ),
        (
            MAGIC + b'{"service_version": "1", "schema_version": true,'
            b' "created_at": "now", "sha256": "x"}\n',
            "unreadable manifest",
        ),
    ],
)
def test_broken_files(tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "broken.bak"
    path.write_bytes(content)
    with pytest.raises(BackupError, match=message):
        read_backup(path, cipher.new_key(), tmp_path / "out.db")


def _database(tmp_path: Path) -> Path:
    path = tmp_path / "x.db"
    Database(path).close()
    return path


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_checksum_and_schema_mismatch(tmp_path: Path) -> None:
    db = _database(tmp_path)
    master = cipher.new_key()
    bad_sum = Manifest("1", inspect_file(db), "now", "0" * 64)
    write_backup(db, bad_sum, master, tmp_path / "sum.bak")
    with pytest.raises(BackupError, match="checksum"):
        read_backup(tmp_path / "sum.bak", master, tmp_path / "out.db")
    assert not (tmp_path / "out.db").exists()

    wrong_schema = Manifest("1", 42, "now", _digest(db))
    write_backup(db, wrong_schema, master, tmp_path / "schema.bak")
    with pytest.raises(BackupError, match="does not match its manifest"):
        read_backup(tmp_path / "schema.bak", master, tmp_path / "out.db")

    not_a_db = tmp_path / "garbage"
    not_a_db.write_bytes(b"garbage" * 100)
    write_backup(
        not_a_db,
        Manifest("1", 1, "now", _digest(not_a_db)),
        master,
        tmp_path / "garbage.bak",
    )
    with pytest.raises(BackupError):
        read_backup(tmp_path / "garbage.bak", master, tmp_path / "out.db")


def test_a_newer_schema_is_not_restored(tmp_path: Path) -> None:
    path = _database(tmp_path)
    raw = sqlite3.connect(path)
    with raw:
        raw.execute("UPDATE meta SET value = '999' WHERE key = 'schema_version'")
    raw.close()
    master = cipher.new_key()
    write_backup(
        path, Manifest("1", 999, "now", _digest(path)), master, tmp_path / "future.bak"
    )
    with pytest.raises(BackupError, match="update the service"):
        restore_backup(tmp_path / "future.bak", master, tmp_path / "target.db")
    assert not (tmp_path / "target.db.restoring").exists()


def test_inspect_rejects_non_databases(tmp_path: Path) -> None:
    path = tmp_path / "x"
    path.write_bytes(b"not a database at all" * 50)
    with pytest.raises(ValueError):
        inspect_file(path)


# --- version 2 in blocks, version 1 read --------------------------------------


@pytest.fixture
def small_blocks(monkeypatch: pytest.MonkeyPatch) -> int:
    """Blocks of 1 KiB, so a small database fills many."""
    monkeypatch.setattr(blocks, "BLOCK", 1024)
    return 1024


def _blocks_of(tmp_path: Path) -> tuple[Path, bytes, bytes, list[bytes]]:
    """A database backed up in small blocks: the backup, the master key,
    its header and each block as written."""
    db = _database(tmp_path)
    master = cipher.new_key()
    target = tmp_path / "blocks.bak"
    write_backup(
        db, Manifest("1", inspect_file(db), "now", _digest(db)), master, target
    )
    raw = target.read_bytes()
    end = raw.index(b"\n", len(MAGIC)) + 1
    header, rest = raw[:end], raw[end:]
    records = []
    while rest:
        size = int.from_bytes(rest[13:17], "big")
        records.append(rest[: 17 + size])
        rest = rest[17 + size :]
    return target, master, header, records


def test_a_backup_is_written_and_read_in_blocks(
    tmp_path: Path, small_blocks: int
) -> None:
    target, master, _, records = _blocks_of(tmp_path)
    db = tmp_path / "x.db"
    assert len(records) == -(-db.stat().st_size // small_blocks)
    assert [r[12] for r in records] == [0] * (len(records) - 1) + [1]
    read_backup(target, master, tmp_path / "out.db")
    assert (tmp_path / "out.db").read_bytes() == db.read_bytes()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r[:-1], "truncated"),
        (lambda r: [r[1], r[0], *r[2:]], "does not decrypt"),
        (lambda r: [*r, r[-1]], "more than its backup"),
        (lambda r: [*r[:-2], r[-2][:12] + b"\x01" + r[-2][13:]], "does not decrypt"),
        (lambda r: [r[0][:-1] + bytes([r[0][-1] ^ 1]), *r[1:]], "does not decrypt"),
    ],
    ids=["last dropped", "swapped", "appended", "marked last early", "bit flipped"],
)
def test_a_block_altered_is_found(
    tmp_path: Path, small_blocks: int, change: object, message: str
) -> None:
    target, master, header, records = _blocks_of(tmp_path)
    target.write_bytes(header + b"".join(change(records)))  # type: ignore[operator]
    with pytest.raises(BackupError, match=message):
        read_backup(target, master, tmp_path / "out.db")
    assert not (tmp_path / "out.db").exists()


def test_a_backup_of_version_1_is_still_read(tmp_path: Path) -> None:
    db = _database(tmp_path)
    master = cipher.new_key()
    manifest = Manifest("0.2.0", inspect_file(db), "now", _digest(db))
    header = MAGIC_1 + json.dumps(asdict(manifest)).encode() + b"\n"
    key = cipher.derive(master, b"mailbox-service backup v1")
    found = cipher.encrypt(key, db.read_bytes(), header)
    nonce, sealed = found.nonce, found.ciphertext
    (tmp_path / "old.bak").write_bytes(header + nonce + sealed)
    assert read_backup(tmp_path / "old.bak", master, tmp_path / "out.db") == manifest
    assert (tmp_path / "out.db").read_bytes() == db.read_bytes()


@pytest.mark.parametrize("schema", [25, 29])
def test_a_restore_of_an_older_schema_leaves_nothing_of_its_own(
    tmp_path: Path, schema: int
) -> None:
    """The backup is the copy: the file restored from it is migrated
    without one beside it, and without the lock of a running service."""
    path = tmp_path / "old.db"
    if schema == 25:
        at_schema(path, schema).close()
    else:
        Database(path, schema=schema).close()
    master = cipher.new_key()
    manifest = Manifest("1", schema, "now", _digest(path))
    write_backup(path, manifest, master, tmp_path / "b")
    target = tmp_path / "data" / "mailbox.db"
    restore_backup(tmp_path / "b", master, target)
    assert inspect_file(target) == SCHEMA_VERSION
    assert list(target.parent.glob("*before-schema-*")) == []
    assert list(target.parent.glob("*.restoring*")) == []


# --- version 3, the export ------------------------------------------------------


def _source(tmp_path: Path) -> Database:
    """A database with every table filled: the seed of schema 25, migrated."""
    return seed_25(tmp_path / "source.db")


def test_a_backup_of_version_3_holds_the_export(tmp_path: Path) -> None:
    source = _source(tmp_path)
    master = cipher.new_key()
    target = tmp_path / "three.bak"
    written = create_backup(source, master, target, "9.9.9", format=3)
    raw = target.read_bytes()
    assert raw.startswith(MAGIC_3)
    assert b"two@example.org" not in raw
    assert not (tmp_path / "three.bak.export").exists()
    assert written.rows == {
        t.name: len(list(source.rows(t.name))) for t in source.tables()
    }

    manifest = read_backup(target, master, tmp_path / "out.db")
    assert manifest == written
    assert manifest.format == 3
    assert not (tmp_path / "out.db.export").exists()
    out = Database(tmp_path / "out.db")
    for table in source.tables():
        assert list(out.rows(table.name)) == list(source.rows(table.name)), table
    out.close()
    with pytest.raises(BackupError, match="does not decrypt"):
        read_backup(target, cipher.new_key(), tmp_path / "wrong.db")
    assert not (tmp_path / "wrong.db").exists()
    source.close()


def test_a_backup_of_version_3_writes_nothing_in_plain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source(tmp_path)
    folder = tmp_path / "backups"
    folder.mkdir()
    seen: list[dict[str, bytes]] = []
    rows = Fixed.rows

    def watched(self: Fixed, table: str) -> Iterator[tuple[Any, ...]]:
        seen.append({p.name: p.read_bytes() for p in folder.iterdir()})
        yield from rows(self, table)

    monkeypatch.setattr(Fixed, "rows", watched)
    create_backup(source, cipher.new_key(), folder / "three.bak", "9.9.9", format=3)
    source.close()
    assert seen
    assert all(set(files) <= {"three.bak"} for files in seen)
    assert not any(b"two@example.org" in d for f in seen for d in f.values())
    assert [p.name for p in folder.iterdir()] == ["three.bak"]


def test_records_that_change_between_the_passes_remove_the_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source(tmp_path)
    passes: list[int] = []

    def changing(records: Records, out: Sink) -> dict[str, int]:
        passes.append(1)
        out.write(b"pass %d" % len(passes))
        return {}

    monkeypatch.setattr(export, "export_records", changing)
    target = tmp_path / "three.bak"
    with pytest.raises(BackupError, match="records changed"):
        create_backup(source, cipher.new_key(), target, "9.9.9", format=3)
    source.close()
    assert len(passes) == 2
    assert not target.exists()


@pytest.mark.parametrize("staged", ["mailbox.db.verifying", "mailbox.db.restoring"])
def test_reading_version_3_writes_nothing_in_plain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, staged: str
) -> None:
    source = _source(tmp_path)
    master = cipher.new_key()
    backup = tmp_path / "three.bak"
    create_backup(source, master, backup, "9.9.9", format=3)
    source.close()
    folder = tmp_path / "data"
    folder.mkdir()
    # Left by a crash of an earlier version, in plain.
    (folder / f"{staged}.export").write_bytes(b"left by a crash")
    seen: list[str] = []
    fill = stored_database.Database.fill

    def watched(self: stored_database.Database, *args: Any) -> int:
        seen.extend(p.name for p in folder.iterdir())
        return fill(self, *args)

    monkeypatch.setattr(stored_database.Database, "fill", watched)
    if staged.endswith("verifying"):
        verify_backup(backup, master, folder / staged)
    else:
        restore_backup(backup, master, folder / "mailbox.db")
    assert seen
    assert not any(name.endswith(".export") for name in seen)
    assert not any(p.name.endswith(".export") for p in folder.iterdir())


def test_a_block_of_version_3_altered_is_found(
    tmp_path: Path, small_blocks: int
) -> None:
    source = _source(tmp_path)
    master = cipher.new_key()
    target = tmp_path / "three.bak"
    create_backup(source, master, target, "9.9.9", format=3)
    source.close()
    raw = target.read_bytes()
    end = raw.index(b"\n", len(MAGIC_3)) + 1
    header, rest = raw[:end], raw[end:]
    records = []
    while rest:
        size = int.from_bytes(rest[13:17], "big")
        records.append(rest[: 17 + size])
        rest = rest[17 + size :]
    assert len(records) > 2
    for change, message in (
        (records[:-1], "truncated"),
        ([records[1], records[0], *records[2:]], "does not decrypt"),
        ([*records, records[-1]], "more than its backup"),
        (
            [records[0][:-1] + bytes([records[0][-1] ^ 1]), *records[1:]],
            "does not decrypt",
        ),
    ):
        target.write_bytes(header + b"".join(change))
        with pytest.raises(BackupError, match=message):
            read_backup(target, master, tmp_path / "out.db")
        assert not (tmp_path / "out.db").exists()
        assert not (tmp_path / "out.db.export").exists()


def test_a_version_3_before_schema_26_is_refused(tmp_path: Path) -> None:
    export = tmp_path / "export"
    export.write_bytes(b"")
    master = cipher.new_key()
    manifest = Manifest("1", 25, "now", _digest(export), rows={}, format=3)
    write_backup(export, manifest, master, tmp_path / "old.bak")
    with pytest.raises(BackupError, match="does not match its manifest"):
        read_backup(tmp_path / "old.bak", master, tmp_path / "out.db")
    newer = Manifest("1", 999, "now", _digest(export), rows={}, format=3)
    write_backup(export, newer, master, tmp_path / "new.bak")
    with pytest.raises(BackupError, match="update the service first"):
        read_backup(tmp_path / "new.bak", master, tmp_path / "out.db")
    assert not (tmp_path / "out.db").exists()
