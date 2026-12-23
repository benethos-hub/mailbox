"""``settings``: each setting read while the service runs, its value and
where it comes from, never a secret's value, and the changes on the
host of those the database rules."""

from __future__ import annotations

from pathlib import Path

import pytest

from benethos_mailbox_service.assembly import opened
from benethos_mailbox_service.cli import main
from benethos_mailbox_service.config import load_settings
from benethos_mailbox_service.data.storage import SettingsState, StoredSetting
from benethos_mailbox_service.domain.settings import SecretProbe
from benethos_mailbox_service.errors import BadRequestError

from .clocks import NOW
from .conftest import PipedStdin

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
    monkeypatch.setenv("MAILBOX_SERVICE_OAUTH_MICROSOFT_TENANT", "common")
    assert main(["settings", "list", "--env-file", str(named)]) == 0
    out = capsys.readouterr().out
    audit = _line(out, "MAILBOX_SERVICE_AUDIT_DAYS")
    assert " 30 " in audit and "(taken from the configuration)" in audit
    client = _line(out, "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_ID")
    assert f"(settings file {named.resolve()})" in client
    tenant = _line(out, "MAILBOX_SERVICE_OAUTH_MICROSOFT_TENANT")
    # The app of Microsoft is taken into the database, which rules it.
    assert " common " in tenant and "(taken from the configuration)" in tenant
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
        "20 settings are read at the start alone, not listed here."
    )


def _stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *lines: str) -> str:
    """A settings file of a stored service with its keys made. A new
    installation: the database is the source from its first start."""
    for name in ("DATA_DIR", "STORAGE", "KEY_PROVIDER"):
        monkeypatch.delenv(f"MAILBOX_SERVICE_{name}")
    named = tmp_path / "service.env"
    named.write_text(
        "MAILBOX_SERVICE_STORAGE=sqlite\n"
        "MAILBOX_SERVICE_DATA_DIR=data\n"
        "MAILBOX_SERVICE_KEY_PROVIDER=file\n"
        "MAILBOX_SERVICE_KEY_FILE=secrets/master.key\n"
        + "".join(f"{line}\n" for line in lines),
        encoding="utf-8",
    )
    assert main(["keys", "init", "--env-file", str(named)]) == 0
    return str(named)


def _state(named: str) -> SettingsState:
    """What the database of the settings file ``named`` holds."""
    with opened(load_settings(Path(named))) as services:
        return services.repositories.settings.state()


def test_a_setting_set_and_unset_on_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch)
    capsys.readouterr()
    assert (
        main(["settings", "set", "connect_loopback", "true", "--env-file", named]) == 0
    )
    assert "Changed connect_loopback" in capsys.readouterr().err
    assert main(["settings", "list", "--env-file", named]) == 0
    out = capsys.readouterr().out
    assert out.startswith("The changeable settings come from the database.")
    loopback = _line(out, "MAILBOX_SERVICE_CONNECT_LOOPBACK")
    assert " true " in loopback and "(changed) changeable" in loopback
    hosts = ["settings", "set", "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS"]
    assert main([*hosts, '["claude.ai"]', "--env-file", named]) == 0
    assert main(["settings", "unset", "connect_loopback", "--env-file", named]) == 0
    assert main(["settings", "list", "--env-file", named]) == 0
    out = capsys.readouterr().out
    assert "(default) changeable" in _line(out, "MAILBOX_SERVICE_CONNECT_LOOPBACK")
    assert ' ["claude.ai"] ' in _line(out, "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS")


def test_a_refused_change_names_the_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch)
    capsys.readouterr()
    hosts = ["settings", "set", "connect_redirect_hosts"]
    assert main([*hosts, '["not a host"]', "--env-file", named]) != 0
    assert "holds a value that is no host" in capsys.readouterr().err
    assert main([*hosts, "claude.ai", "--env-file", named]) != 0
    assert "written as JSON" in capsys.readouterr().err
    kinds = ["settings", "set", "providers", '["fax"]', "--env-file", named]
    assert main(kinds) != 0
    assert "not a kind of account" in capsys.readouterr().err
    app = ["settings", "set", "oauth_microsoft_client_id", "other"]
    assert main([*app, "--env-file", named]) != 0
    assert "changes with the app" in capsys.readouterr().err
    tenant = ["settings", "app", "google", "--tenant", "contoso.example"]
    assert main([*tenant, "--env-file", named]) != 0
    assert "the app google has no tenant" in capsys.readouterr().err


def test_the_way_back_and_the_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch, "MAILBOX_SERVICE_CONNECT_LOOPBACK=true")
    assert (
        main(["settings", "set", "connect_loopback", "false", "--env-file", named]) == 0
    )
    capsys.readouterr()
    assert main(["settings", "use-file", "--env-file", named]) == 0
    out = capsys.readouterr().out
    assert "MAILBOX_SERVICE_CONNECT_LOOPBACK=false" in out
    assert main(["settings", "list", "--env-file", named]) == 0
    out = capsys.readouterr().out
    assert out.startswith("The settings come from the environment")
    assert main(["settings", "import", "--env-file", named]) != 0
    assert "import with the word to overwrite" in capsys.readouterr().err
    assert main(["settings", "import", "--overwrite", "--env-file", named]) == 0
    assert "Took connect_loopback" in capsys.readouterr().err
    assert main(["settings", "list", "--env-file", named]) == 0
    loopback = _line(capsys.readouterr().out, "MAILBOX_SERVICE_CONNECT_LOOPBACK")
    assert " true " in loopback and "taken from the configuration" in loopback


def test_the_way_back_names_a_row_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No line says what it held: the value of the configuration applies."""
    named = _stored(tmp_path, monkeypatch)
    with opened(load_settings(Path(named))) as services:
        services.repositories.settings.write(
            [StoredSetting("audit_days", "99999", "changed", NOW)]
        )
    capsys.readouterr()
    assert main(["settings", "use-file", "--env-file", named]) == 0
    said = capsys.readouterr().err
    assert "MAILBOX_SERVICE_AUDIT_DAYS is stored in a form" in said
    assert "Every value stays" not in said


def test_a_change_needs_a_stored_service(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = str(_file(tmp_path))
    assert (
        main(["settings", "set", "connect_loopback", "true", "--env-file", named]) != 0
    )
    assert "sqlite or postgres" in capsys.readouterr().err


def test_the_app_of_a_provider_in_one_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch)
    secret = tmp_path / "google-secret"
    secret.write_text(NEVER_PRINTED, encoding="utf-8")
    app = ["settings", "app", "google", "--env-file", named]
    assert main([*app, "--client-id", "c-1", "--secret-file", str(secret)]) == 0
    assert "Changed the app google" in capsys.readouterr().err
    assert main(["settings", "list", "--env-file", named]) == 0
    out = capsys.readouterr().out
    assert " c-1 " in _line(out, "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_ID")
    google = _line(out, "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET")
    assert "  set  " in google and "(changed) changeable" in google
    # Asked without being shown, here from stdin.
    monkeypatch.setattr("sys.stdin", PipedStdin("another-value-never-printed\n"))
    assert main([*app, "--secret-asked"]) == 0
    # No account of the provider to try it on.
    assert "The new secret was not tried" in capsys.readouterr().err
    assert main([*app, "--remove"]) == 0
    assert main(["settings", "list", "--env-file", named]) == 0
    out = capsys.readouterr().out
    assert "not set" in _line(out, "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET")
    assert NEVER_PRINTED not in out and "another-value" not in out


def test_an_empty_secret_file_removes_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch)
    secret = tmp_path / "microsoft-secret"
    secret.write_text(NEVER_PRINTED, encoding="utf-8")
    app = ["settings", "app", "microsoft", "--env-file", named]
    given = ["--secret-file", str(secret)]
    assert main([*app, "--client-id", "c-1", *given]) == 0
    for empty in ("", " \n"):
        secret.write_text(empty, encoding="utf-8")
        capsys.readouterr()
        assert main([*app, *given]) == 1
        assert "holds no client secret" in capsys.readouterr().err
    held = _state(named).rows["oauth_microsoft_client_secret"]
    assert held.sealed is not None
    # The one way to remove it.
    assert main([*app, "--without-secret"]) == 0
    assert _state(named).rows.get("oauth_microsoft_client_secret") != held


def test_a_secret_is_never_an_argument(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch)
    capsys.readouterr()
    secret = ["settings", "set", "oauth_google_client_secret", NEVER_PRINTED]
    assert main([*secret, "--env-file", named]) != 0
    err = capsys.readouterr().err
    assert "never an argument" in err and NEVER_PRINTED not in err
    app = ["settings", "app", "google", "--client-id", "c-1", "--env-file", named]
    assert main(app) != 0
    assert "both its id" in capsys.readouterr().err
    assert main(["settings", "app", "microsoft", "--env-file", named]) != 0
    assert "name a setting of the app" in capsys.readouterr().err


def test_a_secret_the_provider_refuses_is_not_written_on_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = _stored(tmp_path, monkeypatch)
    secret = tmp_path / "google-secret"
    secret.write_text(NEVER_PRINTED, encoding="utf-8")
    app = ["settings", "app", "google", "--env-file", named]
    assert main([*app, "--client-id", "c-1", "--secret-file", str(secret)]) == 0

    async def refused(*_: object) -> None:
        raise BadRequestError("google refused this secret, nothing was changed")

    monkeypatch.setattr(SecretProbe, "tried", refused)
    capsys.readouterr()
    before = _state(named)
    assert before.rows["oauth_google_client_secret"].sealed is not None
    monkeypatch.setattr("sys.stdin", PipedStdin("another-value-never-printed\n"))
    assert main([*app, "--secret-asked"]) != 0
    assert "google refused this secret" in capsys.readouterr().err
    assert main(["settings", "list", "--env-file", named]) == 0
    google = _line(capsys.readouterr().out, "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_ID")
    assert " c-1 " in google
    # The secret as well: the sealed value is the one stored before.
    assert _state(named) == before


def test_the_addresses_to_fetch_from_change_on_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Empty by default, set as a JSON list, a refused entry named by the
    rule it breaks and never by its value."""
    named = _stored(tmp_path, monkeypatch)
    capsys.readouterr()
    assert main(["settings", "list", "--env-file", named]) == 0
    line = _line(capsys.readouterr().out, "MAILBOX_SERVICE_ATTACH_URLS")
    assert line.split()[1:] == ["[]", "(default)", "changeable"]
    urls = ["settings", "set", "attach_urls"]
    allowed = '["https://files.example.org/shared/","http://127.0.0.1:8080/v1/links/"]'
    assert main([*urls, allowed, "--env-file", named]) == 0
    assert main(["settings", "list", "--env-file", named]) == 0
    line = _line(capsys.readouterr().out, "MAILBOX_SERVICE_ATTACH_URLS")
    assert "files.example.org/shared/" in line and "(changed)" in line
    refused = '["http://files.example.org/private-name/"]'
    assert main([*urls, refused, "--env-file", named]) != 0
    said = capsys.readouterr().err
    assert "http only for 127.0.0.1, ::1 or localhost" in said
    assert "private-name" not in said
