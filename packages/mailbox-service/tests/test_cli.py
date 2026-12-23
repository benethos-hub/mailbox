from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_service import __version__, config
from benethos_mailbox_service.cli import main, parser
from benethos_mailbox_service.config import Settings, load_settings

from .source_helpers import REPOSITORY


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def no_server(
    monkeypatch: pytest.MonkeyPatch, seen: list[Any] | None = None, started: bool = True
) -> None:
    """``serve`` up to the server, whose run only notes its configuration
    and returns as after a signal."""
    import uvicorn

    def run(self: uvicorn.Server, sockets: object = None) -> None:
        if seen is not None:
            seen.append(self.config)
        self.started = started

    monkeypatch.setattr(uvicorn.Server, "run", run)


def test_serve_starts_uvicorn(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[Any] = []
    no_server(monkeypatch, seen)
    assert main(["serve", "--port", "9999"]) == 0
    [config] = seen
    assert (config.port, config.host) == (9999, "127.0.0.1")
    # stderr, and the lines the log page shows.
    assert config.log_config["root"]["handlers"] == ["stderr", "book"]
    # The log names where the settings came from, nothing is printed.
    assert "settings: " not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("named", "believed"), [(None, "127.0.0.1"), ("10.0.0.7", "10.0.0.7")]
)
def test_the_setting_alone_says_which_proxy_is_believed(
    monkeypatch: pytest.MonkeyPatch, named: str | None, believed: str
) -> None:
    """uvicorn reads a variable without the service's prefix by itself."""
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    if named is not None:
        monkeypatch.setenv("MAILBOX_SERVICE_FORWARDED_ALLOW_IPS", named)
    seen: list[Any] = []
    no_server(monkeypatch, seen)
    assert main(["serve", "--port", "9999"]) == 0
    assert seen[0].forwarded_allow_ips == believed


def test_a_server_that_never_started_ends_as_uvicorn_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_server(monkeypatch, started=False)
    with pytest.raises(SystemExit) as ended:
        main(["serve", "--port", "9999"])
    assert ended.value.code == 3


def test_the_start_names_the_settings_and_the_database(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from fastapi.testclient import TestClient

    from benethos_mailbox_service.assembly import create_app
    from benethos_mailbox_service.data.storage import SCHEMA_VERSION

    settings = Settings(storage="sqlite", data_dir=tmp_path, sync_interval=0)
    named = tmp_path / "service.env"
    with caplog.at_level("INFO"), TestClient(create_app(settings, settings_file=named)):
        pass
    lines = [r.getMessage() for r in caplog.records if r.levelname == "INFO"]
    assert lines == [
        f"the service created the database with schema {SCHEMA_VERSION}",
        "the service took sync_interval from the configuration into the database",
        f"the service started: settings from {named}, database "
        f"{settings.database_path}, schema {SCHEMA_VERSION}",
        "the service stopped",
    ]


def test_the_start_in_memory_names_no_database(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from fastapi.testclient import TestClient

    from benethos_mailbox_service.assembly import create_app

    settings = Settings(storage="memory", sync_interval=0)
    with caplog.at_level("INFO"), TestClient(create_app(settings)):
        pass
    assert (
        "the service started: settings from the environment alone, storage in "
        "memory" in caplog.text
    )


def test_default_data_dir_is_under_data_in_the_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("MAILBOX_SERVICE_DATA_DIR")
    monkeypatch.chdir(tmp_path)
    assert Settings().database_path == (
        tmp_path.resolve() / "data" / "benethos-mailbox-service" / "mailbox.db"
    )


def test_env_example_holds_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "MAILBOX_SERVICE_DATA_DIR",
        "MAILBOX_SERVICE_STORAGE",
        "MAILBOX_SERVICE_KEY_PROVIDER",
        "MAILBOX_SERVICE_SYNC_INTERVAL",
    ):
        monkeypatch.delenv(name, raising=False)
    example = REPOSITORY / "config" / "benethos-mailbox-service" / ".env.example"
    from_file = Settings(_env_file=example)  # type: ignore[call-arg]
    defaults = Settings(_env_file=None)  # type: ignore[call-arg]
    assert from_file == defaults


@pytest.mark.parametrize(
    ("settings", "named"),
    [
        ({"MAILBOX_SERVICE_LOG_LEVEL": "verbose"}, "MAILBOX_SERVICE_LOG_LEVEL"),
        ({"MAILBOX_SERVICE_PORT": "70000"}, "MAILBOX_SERVICE_PORT"),
        ({"MAILBOX_SERVICE_PORT": "0"}, "MAILBOX_SERVICE_PORT"),
        (
            {
                "MAILBOX_SERVICE_WEBHOOK_FIRST_RETRY": "60",
                "MAILBOX_SERVICE_WEBHOOK_LONGEST_RETRY": "30",
            },
            "webhook_longest_retry",
        ),
        (
            {
                "MAILBOX_SERVICE_IMAP_FIRST_PAUSE": "60",
                "MAILBOX_SERVICE_IMAP_LONGEST_PAUSE": "30",
            },
            "imap_longest_pause",
        ),
        ({"MAILBOX_SERVICE_SIGN_IN_FAILURES": "0"}, "MAILBOX_SERVICE_SIGN_IN_FAILURES"),
        ({"MAILBOX_SERVICE_SYNC_WATCHERS": "0"}, "MAILBOX_SERVICE_SYNC_WATCHERS"),
    ],
)
def test_settings_that_cannot_work_are_named(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    settings: dict[str, str],
    named: str,
) -> None:
    import uvicorn

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("the service must not start")

    monkeypatch.setattr(uvicorn.Server, "run", never)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert main(["serve"]) == 1
    assert named in capsys.readouterr().err


def test_the_log_level_in_any_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_LOG_LEVEL", "WARNING")
    assert Settings().log_level == "warning"


def test_openapi_needs_no_key_and_no_oauth_app(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "file")
    monkeypatch.delenv("MAILBOX_SERVICE_KEY_FILE", raising=False)
    monkeypatch.setenv("MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID", "client-1")
    monkeypatch.setenv(
        "MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_SECRET_FILE", str(tmp_path / "none")
    )
    assert main(["openapi"]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["info"]["title"] == "mailbox-service"
    assert err == ""


def test_alert_rules_need_no_key_and_no_oauth_app(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A file for rule_files of Prometheus: one group, eight alerts."""
    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "file")
    monkeypatch.delenv("MAILBOX_SERVICE_KEY_FILE", raising=False)
    monkeypatch.setenv("MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID", "client-1")
    monkeypatch.setenv(
        "MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_SECRET_FILE", str(tmp_path / "none")
    )
    assert main(["alert-rules"]) == 0
    out, err = capsys.readouterr()
    assert err == "" and out.endswith("\n")
    rules = [line for line in out.splitlines() if not line.startswith("#")]
    assert rules[:3] == ["groups:", "  - name: mailbox", "    rules:"]
    alerts = [line.strip() for line in rules if line.lstrip().startswith("- alert:")]
    assert alerts == [
        "- alert: MailboxAccountNeedsALook",
        "- alert: MailboxSyncStalls",
        "- alert: MailboxWebhookFails",
        "- alert: MailboxSendUnknown",
        "- alert: MailboxNotAnswering",
        "- alert: MailboxMemoryHigh",
        "- alert: MailboxMemoryRises",
        "- alert: MailboxRestarts",
    ]
    assert "\t" not in out


@pytest.mark.parametrize("command", [["openapi"], ["keys", "generate"]])
def test_every_command_takes_the_settings_file(
    command: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Also the two that read no settings: before or after the command."""
    settings = tmp_path / "service.env"
    settings.write_text("", encoding="utf-8")
    assert main([*command, "--env-file", str(settings)]) == 0
    assert main(["--env-file", str(settings), *command]) == 0
    assert capsys.readouterr().out


# --- the settings file ----------------------------------------------------------------


def settings_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A settings file with relative paths in a folder of its own, and a
    working directory elsewhere. What the tests set in the environment
    would win over the file, so it goes."""
    for name in ("DATA_DIR", "STORAGE", "KEY_PROVIDER"):
        monkeypatch.delenv(f"MAILBOX_SERVICE_{name}")
    folder = tmp_path / "etc"
    folder.mkdir()
    (folder / "service.env").write_text(
        "MAILBOX_SERVICE_STORAGE=sqlite\n"
        "MAILBOX_SERVICE_DATA_DIR=data\n"
        "MAILBOX_SERVICE_KEY_PROVIDER=file\n"
        "MAILBOX_SERVICE_KEY_FILE=secrets/master.key\n",
        encoding="utf-8",
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    return folder


@pytest.mark.parametrize("by", ["option", "variable"])
def test_a_named_settings_file_is_the_base_of_relative_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, by: str
) -> None:
    folder = settings_folder(tmp_path, monkeypatch)
    named = Path("..") / "etc" / "service.env"
    if by == "variable":
        monkeypatch.setenv("MAILBOX_SERVICE_ENV_FILE", str(named))
    settings = load_settings(named if by == "option" else None)
    assert settings.storage == "sqlite"
    assert settings.database_path == folder.resolve() / "data" / "mailbox.db"
    assert settings.key_file == folder.resolve() / "secrets" / "master.key"


def test_an_absolute_path_in_a_named_file_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = settings_folder(tmp_path, monkeypatch)
    elsewhere = (tmp_path / "db").resolve()
    with (folder / "service.env").open("a", encoding="utf-8") as file:
        file.write(f"MAILBOX_SERVICE_DATA_DIR={elsewhere}\n")
    assert load_settings(folder / "service.env").data_dir == elsewhere


@pytest.mark.parametrize("folder", ["config", "data"])
def test_the_repository_layout_in_the_working_directory_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    """Either folder of the repository's layout keeps an installation
    where it was: relative paths count from the working directory."""
    settings_folder(tmp_path, monkeypatch)
    (Path(folder) / "benethos-mailbox-service").mkdir(parents=True)
    assert config.folders().origin == "working directory"
    assert load_settings().data_dir == Path("data/benethos-mailbox-service")


def test_without_the_repository_the_folders_of_the_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings_folder(tmp_path, monkeypatch)
    # In tmp_path, see conftest.py.
    found = config.system.system_folders(config.APP)
    assert config.folders().origin == "system"
    assert load_settings().data_dir == found.data
    assert config.settings_file() is None

    found.config.mkdir(parents=True)
    (found.config / ".env").write_text(
        "MAILBOX_SERVICE_KEY_PROVIDER=file\nMAILBOX_SERVICE_KEY_FILE=master.key\n",
        encoding="utf-8",
    )
    settings = load_settings()
    assert settings.key_file == found.config / "master.key"
    assert settings.data_dir == found.data
    assert config.settings_file() == (found.config / ".env").resolve()
    (found.config / ".env").write_text(
        "MAILBOX_SERVICE_DATA_DIR=db\n", encoding="utf-8"
    )
    assert load_settings().data_dir == found.config / "db"


def test_paths_names_the_folders_and_never_a_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = settings_folder(tmp_path, monkeypatch)
    value = "s3cret-value"
    with (folder / "service.env").open("a", encoding="utf-8") as file:
        file.write("MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID=client-1\n")
        file.write(f"MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_SECRET={value}\n")
    assert main(["paths", "--env-file", str(folder / "service.env")]) == 0
    out = capsys.readouterr().out
    assert "the file named on purpose" in out
    assert str((folder / "data" / "mailbox.db").resolve()) in out
    assert f"the key file {(folder / 'secrets' / 'master.key').resolve()}" in out
    assert value not in out

    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "file")
    assert main(["paths"]) == 0
    out = capsys.readouterr().out
    found = config.system.system_folders(config.APP)
    assert "the folders of the operating system" in out
    assert "(not there, the defaults apply)" in out
    assert f"Suggested: {(found.config / 'master.key').resolve()}" in out


@pytest.mark.parametrize(
    "command",
    [
        ["serve"],
        ["users", "create-admin"],
        ["keys", "init"],
        ["backup", "out.backup"],
        ["restore", "in.backup"],
    ],
)
def test_every_command_refuses_a_named_file_that_is_not_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    missing = tmp_path / "missing.env"
    assert main([*command, "--env-file", str(missing)]) == 1
    assert f"settings file {missing} not found" in capsys.readouterr().err


def test_the_option_goes_before_or_after_the_command() -> None:
    parse = parser().parse_args
    assert parse(["--env-file", "a.env", "users", "create-admin"]).env_file == Path(
        "a.env"
    )
    assert parse(["users", "create-admin", "--env-file", "b.env"]).env_file == Path(
        "b.env"
    )
    assert parse(["--env-file", "a.env", "serve", "--env-file", "b.env"]).env_file == (
        Path("b.env")
    )
    assert parse(["serve"]).env_file is None


def test_the_commands_keep_their_data_beside_a_named_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Started from another folder, every command finds the same data."""
    folder = settings_folder(tmp_path, monkeypatch)
    named = str(folder / "service.env")
    assert main(["keys", "init", "--env-file", named]) == 0
    assert main(["--env-file", named, "users", "create-admin"]) == 0
    assert main(["backup", "copy.backup", "--env-file", named]) == 0
    assert (folder / "secrets" / "master.key").is_file()
    assert (folder / "data" / "mailbox.db").is_file()
    assert (tmp_path / "elsewhere" / "copy.backup").is_file()
    assert not (tmp_path / "elsewhere" / "data").exists()
    capsys.readouterr()


def test_serve_names_the_settings_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from benethos_mailbox_service import assembly

    made: list[dict[str, object]] = []
    no_server(monkeypatch)
    monkeypatch.setattr(assembly, "create_app", lambda settings, **kw: made.append(kw))
    folder = settings_folder(tmp_path, monkeypatch)
    assert main(["serve", "--env-file", str(folder / "service.env")]) == 0
    assert made[-1]["settings_file"] == (folder / "service.env").resolve()
    assert main(["serve"]) == 0
    assert made[-1]["settings_file"] is None


def test_a_command_that_changes_the_database_logs_it_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The host prints to the person at the terminal and writes the same
    to the log (docs/mailbox-service/LOGGING.md rule 6.8)."""
    folder = settings_folder(tmp_path, monkeypatch)
    named = str(folder / "service.env")
    with caplog.at_level("INFO"):
        assert main(["keys", "init", "--env-file", named]) == 0
        assert main(["backup", "copy.backup", "--env-file", named]) == 0
    said = [r.getMessage() for r in caplog.records if ".activity." in r.name]
    assert "the host created the master key and the data key" in said
    assert any(
        line.startswith("the host wrote a backup to copy.backup, schema ")
        for line in said
    )


def test_only_common_writes_to_the_terminal() -> None:
    """A message goes to stderr through ``say``, a result to stdout through
    ``emit``: one place decides which stream may carry a secret."""
    from benethos_mailbox_service import cli

    found = []
    for path in Path(cli.__file__).parent.glob("*.py"):
        if path.name == "common.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Name) and node.id == "print":
                found.append(f"{path.name}:{node.lineno} print")
            if isinstance(node, ast.Attribute) and node.attr in ("stdout", "stderr"):
                found.append(f"{path.name}:{node.lineno} sys.{node.attr}")
    assert found == []


def test_say_to_stderr_emit_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    from benethos_mailbox_service.cli.common import emit, say

    say("Keys created.")
    emit("the-secret")
    assert capsys.readouterr() == ("the-secret\n", "Keys created.\n")


def test_wrong_settings_are_named_without_what_was_given(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID", raising=False)
    monkeypatch.setenv(
        "MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_SECRET",
        "invented-secret-value",  # pragma: allowlist secret
    )
    assert main(["paths"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: wrong settings: ")
    assert err.count("\n") == 1
    assert "client id" in err
    assert "invented-secret-value" not in err
    assert "input_value" not in err


def test_a_secret_file_with_the_mark_of_utf8_in_front(tmp_path: Path) -> None:
    """As PowerShell 5.1 writes a file with ``Out-File -Encoding utf8``."""
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"\xef\xbb\xbfclient-secret\r\n")
    found = Settings(
        _env_file=None,  # type: ignore[call-arg]
        oauth_microsoft_client_id="client-1",
        oauth_microsoft_client_secret_file=secret,
    ).oauth_microsoft_secret()
    assert found is not None and found.get_secret_value() == "client-secret"
