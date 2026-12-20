"""``settings list``: each setting read while the service runs, its
value and where it comes from, never a secret's value."""

from __future__ import annotations

from pathlib import Path

import pytest

from benethos_mailbox_service.cli import main

# What stands in for a client secret here, never printed.
NEVER_PRINTED = "never-printed-by-the-command"


def _file(tmp_path: Path) -> Path:
    named = tmp_path / "service.env"
    named.write_text(
        "MAILBOX_SERVICE_AUDIT_DAYS=30\n"
        "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_ID=client.example.org\n"
        f"MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET={NEVER_PRINTED}\n",
        encoding="utf-8",
    )
    return named


def _line(out: str, variable: str) -> str:
    [found] = [line for line in out.splitlines() if f" {variable} " in line]
    return found


def test_each_value_with_where_it_comes_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _file(tmp_path)
    monkeypatch.setenv("MAILBOX_SERVICE_SYNC_INTERVAL", "60")
    assert main(["settings", "list", "--env-file", str(named)]) == 0
    out = capsys.readouterr().out
    audit = _line(out, "MAILBOX_SERVICE_AUDIT_DAYS")
    assert " 30 " in audit and f"(settings file {named.resolve()})" in audit
    interval = _line(out, "MAILBOX_SERVICE_SYNC_INTERVAL")
    assert " 60 " in interval and "(environment)" in interval
    changes = _line(out, "MAILBOX_SERVICE_CHANGES_DAYS")
    assert " 7 " in changes and "(default)" in changes
    hosts = _line(out, "MAILBOX_SERVICE_CONNECT_RESOURCES")
    assert " [] " in hosts


def test_a_secret_prints_only_whether_it_is_set(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _file(tmp_path)
    assert main(["settings", "list", "--env-file", str(named)]) == 0
    out = capsys.readouterr().out
    google = _line(out, "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET")
    assert "  set  " in google
    microsoft = _line(out, "MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_SECRET")
    assert "not set" in microsoft and "(default)" in microsoft
    assert NEVER_PRINTED not in out


def test_the_settings_of_the_start_are_counted_not_listed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["settings", "list", "--env-file", str(_file(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "MAILBOX_SERVICE_MASTER_KEY" not in out
    assert "MAILBOX_SERVICE_DATABASE_URL" not in out
    assert out.rstrip().endswith(
        "22 settings are read at the start alone, not listed here."
    )
