"""A stored setting this version cannot read, through the command line:
the service names it and does not start, and every command still runs,
the one that mends it first of all. And a backup restored on another
machine, where the master key is stored before anything is opened with
it."""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.cli import main
from benethos_mailbox_service.common.clock import utc_now
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ActivityRecord
from benethos_mailbox_service.data.storage import StoredSetting
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.errors import ConflictError

from ..clocks import NOW
from ..conftest import PipedStdin

# What stands in for a client secret, never printed.
HIDDEN = "a-client-secret-sealed-by-the-vault"


def _machine(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """The environment of a stored service whose files lie in ``folder``."""
    for name, value in {
        "DATA_DIR": str(folder / "data"),
        "STORAGE": "sqlite",
        "KEY_PROVIDER": "file",
        "KEY_FILE": str(folder / "secret" / "master.key"),
    }.items():
        monkeypatch.setenv(f"MAILBOX_SERVICE_{name}", value)
    return Settings()


@pytest.fixture
def kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    settings = _machine(tmp_path / "first", monkeypatch)
    services = build_services(settings)
    services.vault.initialize()
    services.settings.live.take_once()
    services.close()
    return settings


def _store(settings: Settings, name: str, value: str) -> None:
    services = build_services(settings)
    services.repositories.settings.write([StoredSetting(name, value, "changed", NOW)])
    services.close()


@pytest.mark.parametrize(
    ("name", "value", "good"),
    [
        ("audit_days", "999999", "30"),
        ("providers", '["fax"]', '["imap"]'),
        ("connect_resources", '["not a url"]', "[]"),
        # An address the rules took before they refused port 0.
        ("attach_urls", '["https://files.example.org:0/a"]', "[]"),
    ],
)
def test_a_row_it_cannot_read_stops_the_service_and_no_command(
    kept: Settings,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    value: str,
    good: str,
) -> None:
    _store(kept, name, value)
    with pytest.raises(ConflictError, match=f"{name}.*settings unset"):
        build_services(kept)
    assert main(["settings", "list"]) == 0
    [line] = [x for x in capsys.readouterr().out.splitlines() if name.upper() in x]
    assert "the database holds a value this version cannot read" in line
    assert main(["users", "create-admin"]) == 0
    assert main(["backup", str(tmp_path / "out.bak")]) == 0
    assert main(["settings", "set", name, good]) == 0
    build_services(kept).close()
    _store(kept, name, value)
    assert main(["settings", "unset", name]) == 0
    build_services(kept).close()


def _old_records(settings: Settings) -> list[str]:
    """The records of the audit older than the days of the default."""
    services = build_services(settings, take=False)
    found = services.repositories.audit.list(limit=50, before=None)
    services.close()
    return [record.id for record in found if record.id.startswith("evt_old")]


@pytest.mark.parametrize(
    "command",
    [
        ["settings", "set", "audit_days", "36500"],
        ["settings", "unset", "link_seconds"],
        ["settings", "unset", "audit_days"],
        ["users", "create-admin"],
    ],
)
def test_no_command_removes_a_record_while_the_days_to_keep_are_unread(
    kept: Settings, command: list[str]
) -> None:
    services = build_services(kept)
    for number in range(3):
        services.repositories.audit.add(
            ActivityRecord(
                id=f"evt_old{number}",
                at=utc_now() - timedelta(days=400 + number),
                activity="system.setting_changed",
                user_id=None,
                user_name="the host",
                credential=None,
                record=None,
                source=None,
                outcome="done",
                detail="changed",
            )
        )
    services.close()
    _store(kept, "audit_days", "999999")
    assert main(command) == 0
    assert len(_old_records(kept)) == 3


@pytest.mark.parametrize("format", ["2", "3"])
def test_a_backup_with_a_sealed_setting_comes_back_on_another_machine(
    kept: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, format: str
) -> None:
    services = build_services(kept)
    services.settings.live.set_app(
        "google",
        {"oauth_google_client_id": "client-1", "oauth_google_client_secret": HIDDEN},
        HOST,
    )
    assert kept.key_file is not None
    recovery = kept.key_file.read_text(encoding="utf-8").strip()
    services.close()
    backup = tmp_path / "out.bak"
    assert main(["backup", str(backup), "--format", format]) == 0
    other = _machine(tmp_path / "second", monkeypatch)
    monkeypatch.setattr("sys.stdin", PipedStdin(f"{recovery}\n"))
    assert main(["restore", str(backup), "--recovery-key"]) == 0
    again = build_services(other)
    held = again.settings.live.current().oauth_google_client_secret
    again.close()
    assert held is not None and held.get_secret_value() == HIDDEN


def test_beside_a_running_service_a_start_takes_no_setting(
    kept: Settings,
) -> None:
    """What it takes would be written before it learns that another one
    runs."""
    services = build_services(kept)
    rows = services.repositories.settings
    assert services.store is not None
    with services.store.connected() as conn:
        # As before a version that makes one more setting changeable.
        conn.exec_driver_sql("DELETE FROM settings WHERE id = 'audit_days'")
    counter = rows.counter()
    with services.store.serving():
        second = build_services(kept.model_copy(update={"audit_days": 30}))
        second.close()
        assert rows.counter() == counter
    services.close()


def test_the_stored_level_of_the_log_applies_when_the_server_runs(
    kept: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """uvicorn sets up the log once more when its settings are made."""
    _store(kept, "log_level", '"error"')
    levels: list[int] = []

    def run(self: Any, *args: object) -> None:
        self.started = True
        for name in ("benethos_mailbox_service", "uvicorn", "uvicorn.access"):
            levels.append(logging.getLogger(name).level)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    assert main(["serve"]) == 0
    assert levels == [logging.ERROR] * 3


@pytest.mark.parametrize(
    "content",
    [b"MAILBOX_SERVICE_HOST=\xff\xfe\n", b"MAILBOX_SERVICE_ATTACH_URLS=[broken\n"],
)
def test_a_settings_file_that_cannot_be_read_is_a_sentence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes
) -> None:
    named = tmp_path / "service.env"
    named.write_bytes(content)
    assert main(["settings", "list", "--env-file", str(named)]) == 1
    assert capsys.readouterr().err.startswith("error: wrong settings: ")
