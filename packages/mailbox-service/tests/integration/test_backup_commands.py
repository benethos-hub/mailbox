"""The commands of backups in both formats: written, verified and
restored, and the format named in each answer."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.cli import main
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.backup import MAGIC, MAGIC_3
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.secrets import encode_recovery
from benethos_mailbox_service.data.secrets.cipher import KEY_BYTES
from benethos_mailbox_service.data.storage import SCHEMA_VERSION, Database

from ..conftest import PipedStdin, create_account

# A database of 0.19.0, with a row in every table.
SEED = Path(__file__).parents[1] / "data" / "storage" / "seeds" / "schema_29.sql"


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """SQLite storage, a key file, and one account with a password."""
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MAILBOX_SERVICE_STORAGE", "sqlite")
    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "file")
    monkeypatch.setenv(
        "MAILBOX_SERVICE_KEY_FILE", str(tmp_path / "secret" / "master.key")
    )
    services = build_services(Settings())
    services.vault.initialize()
    create_account(
        services.accounts,
        ProviderType.MEMORY,
        "owner@example.com",
        credentials={"password": SecretStr("hunter2")},
    )
    services.close()
    return tmp_path


@pytest.mark.parametrize(
    ("given", "format", "magic"),
    [([], 2, MAGIC), (["--format", "2"], 2, MAGIC), (["--format", "3"], 3, MAGIC_3)],
)
def test_each_format_is_written_verified_and_restored(
    host: Path,
    capsys: pytest.CaptureFixture[str],
    given: list[str],
    format: int,
    magic: bytes,
) -> None:
    target = host / "out" / "mailbox.bak"
    assert main(["backup", str(target), *given]) == 0
    assert f"Backup written in format {format}:" in capsys.readouterr().err
    assert target.read_bytes().startswith(magic)
    assert main(["backup", "verify", str(target)]) == 0
    assert f", format {format}, " in capsys.readouterr().err
    assert main(["restore", str(target)]) == 0
    assert f"It is of format {format}." in capsys.readouterr().err
    services = build_services(Settings())
    [account] = services.adapters.ids()
    assert services.vault.read(account, "password").get_secret_value() == "hunter2"
    services.close()


def test_a_format_it_does_not_know_is_a_usage_error(
    host: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as ended:
        main(["backup", str(host / "b.bak"), "--format", "4"])
    assert ended.value.code == 2
    assert not (host / "b.bak").exists()
    assert main(["backup", "verify", str(host / "b.bak"), "--format", "3"]) == 1
    assert "--format goes with `backup FILE`" in capsys.readouterr().err


def test_a_restore_needs_a_storage_that_keeps_it(
    host: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    backup = host / "b.bak"
    assert main(["backup", str(backup)]) == 0
    monkeypatch.setenv("MAILBOX_SERVICE_STORAGE", "memory")
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(host / "elsewhere"))
    assert main(["restore", str(backup)]) == 1
    assert "MAILBOX_SERVICE_STORAGE=sqlite or postgres" in capsys.readouterr().err
    assert not (host / "elsewhere").exists()


def test_format_2_is_refused_on_a_database_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Refused before the database is reached: format 2 is a file."""
    password = tmp_path / "database_password"
    password.write_text("unused", encoding="utf-8")
    monkeypatch.setenv("MAILBOX_SERVICE_STORAGE", "postgres")
    monkeypatch.setenv(
        "MAILBOX_SERVICE_DATABASE_URL", "postgresql://svc@db.example.org/mailbox"
    )
    monkeypatch.setenv("MAILBOX_SERVICE_DATABASE_PASSWORD_FILE", str(password))
    assert main(["backup", str(tmp_path / "b.bak"), "--format", "2"]) == 1
    assert "format 2 is the file of a SQLite database" in capsys.readouterr().err
    assert not (tmp_path / "b.bak").exists()


def test_a_backup_that_migrated_the_database_says_so(
    host: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whoever wants a way back from an update takes the backup with the
    version before: this one leaves neither to it."""
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(host / "old"))
    path = Settings().database_path
    path.parent.mkdir()
    Database(path, schema=29).close()
    with contextlib.closing(sqlite3.connect(path)) as raw, raw:
        raw.executescript(SEED.read_text(encoding="utf-8"))
    assert main(["backup", str(host / "first.mbx")]) == 0
    said = capsys.readouterr().err
    assert f"migrated from schema 29 to {SCHEMA_VERSION} first" in said
    # The next one had nothing to migrate.
    assert main(["backup", str(host / "second.mbx")]) == 0
    assert "migrated from" not in capsys.readouterr().err


@pytest.mark.parametrize("held", [None, "another"])
@pytest.mark.parametrize("option", [[], ["--replace-master-key"]])
def test_a_restore_whose_key_the_environment_lacks_writes_nothing(
    host: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    held: str | None,
    option: list[str],
) -> None:
    services = build_services(Settings())
    recovery = encode_recovery(services.vault.master_key())
    services.close()
    target = str(host / "mailbox.mbx")
    assert main(["backup", target]) == 0

    # A new machine that takes its key from the environment.
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(host / "new"))
    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "env")
    if held is not None:
        monkeypatch.setenv(
            "MAILBOX_SERVICE_MASTER_KEY", encode_recovery(b"k" * KEY_BYTES)
        )
    monkeypatch.setattr("sys.stdin", PipedStdin(recovery + "\n"))
    capsys.readouterr()
    assert main(["restore", target, "--recovery-key", *option]) == 1
    said = capsys.readouterr().err
    assert "Nothing was restored: set MAILBOX_SERVICE_MASTER_KEY" in said
    assert recovery not in said
    assert not Settings().database_path.exists()

    monkeypatch.setenv("MAILBOX_SERVICE_MASTER_KEY", recovery)
    monkeypatch.setattr("sys.stdin", PipedStdin(recovery + "\n"))
    assert main(["restore", target, "--recovery-key"]) == 0
    assert Settings().database_path.exists()


def test_keys_import_without_a_database_names_the_restore(
    host: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """On a new machine, with a backup and its recovery key: the advice to
    make new keys alone led to a restore that does not decrypt."""
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(host / "new"))
    monkeypatch.setattr("sys.stdin", PipedStdin(encode_recovery(bytes(KEY_BYTES))))
    assert main(["keys", "import"]) == 1
    said = capsys.readouterr().err
    assert "`restore FILE --recovery-key`" in said and "`keys init`" in said


def test_a_restore_names_the_database_it_kept(
    host: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = host / "mailbox.bak"
    assert main(["backup", str(target)]) == 0
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(host / "new"))
    capsys.readouterr()
    assert main(["restore", str(target)]) == 0
    assert "There was no database before." in capsys.readouterr().err
    assert main(["restore", str(target)]) == 0
    [kept] = (host / "new").rglob("*.before-restore-*")
    assert f"The previous database was kept as {kept.name}." in capsys.readouterr().err
