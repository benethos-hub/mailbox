"""The command line: options, the start over stdio, the log."""

from __future__ import annotations

import importlib.util
import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_common.log import redact
from benethos_mailbox_mcp import __version__, cli
from benethos_mailbox_mcp.errors import ToolError
from benethos_mailbox_mcp.programs.token import TokenSettings
from benethos_mailbox_mcp.programs.token import start as token_start
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.tools import client

# What the token may do, as the start reads it.
ALLOWED = {"get_message", "list_folders"}


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert __version__ in capsys.readouterr().out


def test_main_runs_stdio_with_the_allowed_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")

    async def operations() -> set[str]:
        return ALLOWED

    runs: list[tuple[set[str], float, str]] = []

    class Recorded:
        def __init__(self, allowed: set[str], every: float) -> None:
            self.allowed = allowed
            self.every = every

        def run(self, transport: str) -> None:
            runs.append((self.allowed, self.every, transport))

    monkeypatch.setattr(server, "allowed_operations", operations)
    monkeypatch.setattr(
        server,
        "build_server",
        lambda ops, connect=None, every=0, **_: Recorded(set(ops), every),
    )
    cli.main([])
    assert runs == [(ALLOWED, 60, "stdio")]


@pytest.mark.parametrize("name", ["httpx", "httpx2"])
def test_the_log_names_no_request_url(
    name: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for held in cli.log.HELD_AT_WARNING:
        monkeypatch.setattr(logging.getLogger(held), "level", logging.NOTSET)
    cli.log.configure_logging("INFO")
    with caplog.at_level(logging.INFO):
        logging.getLogger(name).info("HTTP Request: GET /v1/messages?q=invoice")
    assert "invoice" not in caplog.text
    assert logging.getLogger(name).getEffectiveLevel() == logging.WARNING


def test_every_held_logger_is_an_installed_module() -> None:
    """A name no installed module logs under holds nothing, as when a
    library moves to new names, the way the MCP library moved to httpx2."""
    missing = [
        n for n in cli.log.HELD_AT_WARNING if importlib.util.find_spec(n) is None
    ]
    assert missing == []


def test_main_without_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")

    async def unreachable() -> set[str]:
        raise ToolError("mailbox-service is not reachable")

    monkeypatch.setattr(server, "allowed_operations", unreachable)
    with pytest.raises(SystemExit, match="not reachable"):
        cli.main([])


def test_main_masks_both_tokens_in_every_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither the service's token nor the bearer token reaches a line."""
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "the-token-of-the-service")
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN", "the-bearer-token-of-mcp")

    async def unreachable() -> set[str]:
        raise ToolError("mailbox-service is not reachable")

    monkeypatch.setattr(server, "allowed_operations", unreachable)
    with pytest.raises(SystemExit):
        cli.main([])
    text = redact.redact("the-token-of-the-service, the-bearer-token-of-mcp")
    assert text == "***, ***"


def test_main_without_a_token() -> None:
    with pytest.raises(SystemExit, match="MAILBOX_SERVICE_TOKEN is not set"):
        cli.main([])


def test_the_start_leaves_no_client_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    """The start runs in an event loop of its own. A client made there would
    carry connections of a closed loop into the server's. The server gets
    the environment as it was read at the start."""

    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    made: list[MailboxClient] = []
    built: list[Callable[[], MailboxClient]] = []

    async def operations() -> set[str]:
        made.append(client())
        return ALLOWED

    def build(
        ops: set[str],
        connect: Callable[[], MailboxClient],
        every: float,
        **_: object,
    ) -> object:
        built.append(connect)
        return type("S", (), {"run": lambda self, transport: None})()

    monkeypatch.setattr(server, "allowed_operations", operations)
    monkeypatch.setattr(server, "build_server", build)
    cli.main([])
    assert made[0]._http.is_closed
    with pytest.raises(RuntimeError):
        client()
    monkeypatch.delenv("MAILBOX_SERVICE_TOKEN")
    assert built[0]().base_url == "http://127.0.0.1:8080"


def test_the_start_names_the_service_and_the_tools(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def operations() -> set[str]:
        return {"list_accounts"}

    monkeypatch.setenv("MAILBOX_SERVICE_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    monkeypatch.setattr(server, "allowed_operations", operations)
    monkeypatch.setattr(
        server,
        "build_server",
        lambda ops, connect=None, every=0, **_: type(
            "S", (), {"run": lambda self, transport: None}
        )(),
    )
    with caplog.at_level(logging.INFO):
        cli.main([])
    assert (
        "serving 2 tools over stdio for mailbox-service at "
        "http://127.0.0.1:8080: list_accounts, server_status" in caplog.text
    )


def test_the_mcp_library_logs_from_warning_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(logging.getLogger("mcp"), "level", logging.NOTSET)
    cli.log.configure_logging("INFO")
    assert logging.getLogger("mcp").getEffectiveLevel() == logging.WARNING


def test_every_line_is_written_as_the_service_writes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lines of ``benethos_mailbox_common.log.lines``: the time in ISO 8601,
    local, to the millisecond, with the offset, and a noted secret
    masked."""
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", root.level)
    cli.log.configure_logging("INFO")
    [handler] = root.handlers
    redact.note("a-token-in-a-line")
    record = logging.makeLogRecord(
        {"created": 1790590342.1239, "name": "benethos_mailbox_mcp.server"}
    )
    record.levelname = "INFO"
    record.msg = "started with a-token-in-a-line"
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.123[+-]\d\d:\d\d INFO     "
        r"benethos_mailbox_mcp\.server: started with \*\*\*",
        handler.format(record),
    )


def _serving_http(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """The calls of ``serve_http``, with a start that asks no service."""

    async def operations() -> set[str]:
        return ALLOWED

    served: list[dict[str, object]] = []
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    monkeypatch.setattr(server, "allowed_operations", operations)
    monkeypatch.setattr(
        server,
        "build_server",
        lambda ops, connect=None, every=0, **_: object(),
    )
    monkeypatch.setattr(
        cli.serving, "serve_http", lambda built, **kwargs: served.append(kwargs)
    )
    return served


@pytest.mark.parametrize(
    "variables",
    [
        {},
        {"MAILBOX_MCP_BEARER_TOKEN": "bearer"},
        {"MAILBOX_MCP_ALLOWED_HOSTS": "mcp.example.org"},
    ],
)
def test_http_on_an_open_address_needs_the_token_and_the_hosts(
    monkeypatch: pytest.MonkeyPatch, variables: dict[str, str]
) -> None:
    served = _serving_http(monkeypatch)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match="MAILBOX_MCP_BEARER_TOKEN and"):
        cli.main(["--transport", "streamable-http", "--host", "0.0.0.0"])
    assert served == []


@pytest.mark.parametrize(
    "allowed", ["MAILBOX_MCP_ALLOWED_HOSTS", "MAILBOX_MCP_ALLOWED_ORIGINS"]
)
def test_http_on_an_open_address_serves_with_the_token_and_the_hosts(
    monkeypatch: pytest.MonkeyPatch, allowed: str
) -> None:
    served = _serving_http(monkeypatch)
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN", "bearer")
    monkeypatch.setenv(allowed, "https://mcp.example.org")
    cli.main(["--transport", "streamable-http", "--host", "0.0.0.0"])
    assert [call["host"] for call in served] == ["0.0.0.0"]


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_origins_that_name_no_host_refuse_the_start(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    """Without a host to check, every request would be refused: the start
    says so before it asks the service."""
    served = _serving_http(monkeypatch)
    asked: list[bool] = []

    async def operations() -> set[str]:
        asked.append(True)
        return ALLOWED

    monkeypatch.setattr(server, "allowed_operations", operations)
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN", "bearer")
    monkeypatch.setenv("MAILBOX_MCP_ALLOWED_ORIGINS", "*://mcp.example.org")
    with pytest.raises(SystemExit, match="set MAILBOX_MCP_ALLOWED_HOSTS"):
        cli.main(["--transport", "streamable-http", "--host", host])
    assert (served, asked) == ([], [])


def test_http_on_loopback_serves_without_them(monkeypatch: pytest.MonkeyPatch) -> None:
    served = _serving_http(monkeypatch)
    cli.main(["--transport", "streamable-http", "--host", "127.0.0.1"])
    assert [call["token"] for call in served] == [None]


def test_the_catalogue_over_http_serves_without_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served: list[dict[str, object]] = []
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", "true")
    monkeypatch.setattr(
        cli.serving, "serve_http", lambda built, **kwargs: served.append(kwargs)
    )
    cli.main(["--transport", "streamable-http", "--host", "0.0.0.0"])
    assert [call["host"] for call in served] == ["0.0.0.0"]


class _StartedError(Exception):
    """Raised in place of the start, once the settings are read."""


def _folders_given(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> list[Path]:
    """The folders the settings hold after ``argv``, the start left out."""
    found: list[list[Path]] = []

    def built(settings: TokenSettings, _: object) -> None:
        found.append(settings.attach_dirs)
        raise _StartedError

    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    monkeypatch.setattr(token_start, "with_tools", built)
    with pytest.raises(_StartedError):
        cli.main(argv)
    return found[0]


def test_attach_dir_takes_several_folders_once_or_repeated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Each value a folder of its own, a comma in it too: the way the
    extension hands its folders over."""
    names = ("a", "b, c", "d")
    for name in names:
        (tmp_path / name).mkdir()
    a, bc, d = (str(tmp_path / name) for name in names)
    wanted = [(tmp_path / name).resolve() for name in names]
    assert _folders_given(monkeypatch, ["--attach-dir", a, bc, d]) == wanted
    argv = ["--attach-dir", a, "--attach-dir", bc, d]
    assert _folders_given(monkeypatch, argv) == wanted


def test_attach_dir_wins_over_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("given", "set"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIRS", str(tmp_path / "set"))
    found = _folders_given(monkeypatch, ["--attach-dir", str(tmp_path / "given")])
    assert found == [(tmp_path / "given").resolve()]


def test_attach_dir_without_a_folder_is_not_given(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An empty field of the extension leaves the option alone, and the
    environment counts."""
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIRS", str(tmp_path))
    assert _folders_given(monkeypatch, ["--attach-dir"]) == [tmp_path.resolve()]
    monkeypatch.delenv("MAILBOX_MCP_ATTACH_DIRS")
    assert _folders_given(monkeypatch, ["--attach-dir"]) == []


def test_attach_dir_with_an_empty_folder_is_not_the_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A client's setting that leaves the option's value empty."""
    monkeypatch.chdir(tmp_path)
    assert _folders_given(monkeypatch, ["--attach-dir", ""]) == []
    assert _folders_given(monkeypatch, ["--attach-dir", " ", ""]) == []
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIRS", str(tmp_path))
    assert _folders_given(monkeypatch, ["--attach-dir", ""]) == [tmp_path.resolve()]


# --- callers with their own tokens ----------------------------------------------------

PASSTHROUGH = {"MAILBOX_MCP_TRANSPORT": "streamable-http"}


def _passing_through(
    monkeypatch: pytest.MonkeyPatch, **variables: str
) -> list[dict[str, object]]:
    """The calls of ``serve_http`` in pass-through, the service never
    asked: ``allowed_operations`` fails the test if it is."""

    async def asked() -> set[str]:
        raise AssertionError("the start asked the service")

    served: list[dict[str, object]] = []
    monkeypatch.delenv("MAILBOX_SERVICE_TOKEN", raising=False)
    for name, value in {**PASSTHROUGH, **variables}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(server, "allowed_operations", asked)
    monkeypatch.setattr(
        cli.serving, "serve_http", lambda built, **kwargs: served.append(kwargs)
    )
    return served


@pytest.mark.parametrize(
    ("variables", "named"),
    [
        (
            {"MAILBOX_MCP_TRANSPORT": "stdio"},
            "MAILBOX_MCP_TRANSPORT: Input should be 'streamable-http'",
        ),
        (
            {"MAILBOX_SERVICE_TOKEN": "a-service-token"},  # pragma: allowlist secret
            "MAILBOX_SERVICE_TOKEN is a setting of the token program",
        ),
        (
            {"MAILBOX_SERVICE_TOKEN_FILE": "token.txt"},
            "MAILBOX_SERVICE_TOKEN_FILE is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_BEARER_TOKEN": "a-bearer-token"},  # pragma: allowlist secret
            "MAILBOX_MCP_BEARER_TOKEN is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_BEARER_TOKEN_FILE": "bearer.txt"},
            "MAILBOX_MCP_BEARER_TOKEN_FILE is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_RIGHTS_SECONDS": "0"},
            "MAILBOX_MCP_RIGHTS_SECONDS: Input should be greater than or equal to 1",
        ),
        (
            {"MAILBOX_MCP_ATTACH_URLS": "https://files.example.org/"},
            "MAILBOX_MCP_ATTACH_URLS is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_ATTACH_DIRS": "outgoing"},
            "MAILBOX_MCP_ATTACH_DIRS is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_HOST": "0.0.0.0"},
            "it needs MAILBOX_MCP_ALLOWED_HOSTS or MAILBOX_MCP_ALLOWED_ORIGINS",
        ),
    ],
)
def test_passthrough_refuses_a_start_by_the_names_of_its_settings(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variables: dict[str, str],
    named: str,
) -> None:
    served = _passing_through(monkeypatch, **variables)
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough"])
    # A setting's rule goes to standard error, as argparse refuses.
    said = f"{caught.value} {capsys.readouterr().err}"
    assert named in said
    for value in variables.values():
        if value not in ("stdio", "0", "0.0.0.0"):
            assert value not in said
    assert served == []


def test_passthrough_has_no_option_of_a_folder_to_attach_from(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    served = _passing_through(monkeypatch)
    with pytest.raises(SystemExit):
        cli.main(["passthrough", "--attach-dir", str(tmp_path)])
    assert "unrecognized arguments: --attach-dir" in capsys.readouterr().err
    assert served == []


def test_passthrough_starts_on_loopback_without_asking_the_service(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    served = _passing_through(monkeypatch)
    with caplog.at_level(logging.INFO):
        cli.main(["passthrough"])
    [call] = served
    assert call["token"] is None
    assert call["callers"] is not None
    assert "each caller with an API token of its own" in caplog.text
    assert "No MAILBOX_MCP_BEARER_TOKEN set" not in caplog.text


def test_passthrough_does_not_start_for_an_address_the_client_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _passing_through(
        monkeypatch,
        MAILBOX_SERVICE_URL="http://mail.example.org:8080",
        MAILBOX_SERVICE_ALLOW_HTTP="0",
    )
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough"])
    assert "MAILBOX_SERVICE_URL is http to mail.example.org" in str(caught.value)
    assert served == []


def test_passthrough_on_an_open_address_needs_the_hosts_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _passing_through(
        monkeypatch,
        MAILBOX_MCP_HOST="0.0.0.0",
        MAILBOX_MCP_ALLOWED_HOSTS="mcp.example.org",
    )
    cli.main(["passthrough"])
    assert [call["host"] for call in served] == ["0.0.0.0"]


def test_a_catalogue_is_the_token_programs(monkeypatch: pytest.MonkeyPatch) -> None:
    served = _passing_through(monkeypatch, MAILBOX_MCP_CATALOGUE="true")
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough"])
    assert "MAILBOX_MCP_CATALOGUE is a setting of the token program" in str(
        caught.value
    )
    assert served == []
