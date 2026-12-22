"""The settings of the MCP server and its optional settings file."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from benethos_mailbox_common.settings import files
from benethos_mailbox_common.values import urls as addresses
from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.programs.oauth import OAuthSettings
from benethos_mailbox_mcp.programs.passthrough import PassthroughSettings
from benethos_mailbox_mcp.programs.token import TokenSettings
from benethos_mailbox_mcp.settings import Base, config

# The real one: conftest.py puts the config folder into a test's own.


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_file_fills_what_the_environment_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    named = write(
        tmp_path / "mcp.env",
        "MAILBOX_SERVICE_URL=http://127.0.0.1:9090\n"
        "MAILBOX_SERVICE_TOKEN=from-the-file\n"  # pragma: allowlist secret
        "MAILBOX_MCP_PORT=9001\n"
        "MAILBOX_MCP_HOST=0.0.0.0\n"
        "PATH=nothing\n",
    )
    monkeypatch.setenv("MAILBOX_MCP_HOST", "127.0.0.2")
    before = dict(os.environ)
    found = config.load_settings(TokenSettings, named)
    assert found.service_url == "http://127.0.0.1:9090"
    assert found.service_token is not None
    assert found.service_token.get_secret_value() == "from-the-file"
    assert found.port == 9001
    assert found.host == "127.0.0.2"  # the environment wins
    assert found.path == "/mcp"  # PATH is none of its settings
    assert dict(os.environ) == before  # nothing of the process changes


def test_the_command_line_wins(tmp_path: Path) -> None:
    named = write(tmp_path / "mcp.env", "MAILBOX_MCP_PORT=9001\n")
    found = config.load_settings(TokenSettings, named, port=9002, host=None)
    assert (found.port, found.host) == (9002, "127.0.0.1")


@pytest.mark.parametrize(
    ("value", "token"), [("", None), ("   ", None), (" abc \n", "abc")]
)
def test_a_bearer_token_of_blanks_is_none(
    monkeypatch: pytest.MonkeyPatch, value: str, token: str | None
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN", value)
    found = config.load_settings(TokenSettings, None).bearer_token
    assert (found.get_secret_value() if found else None) == token


def test_a_setting_is_named_as_it_is_read() -> None:
    assert config.variable("port") == "MAILBOX_MCP_PORT"
    assert config.variable("service_token") == "MAILBOX_SERVICE_TOKEN"
    assert config.variable("MAILBOX_SERVICE_TOKEN") == "MAILBOX_SERVICE_TOKEN"


@pytest.mark.parametrize("kind", [TokenSettings, PassthroughSettings, OAuthSettings])
def test_every_program_names_its_settings_alike(kind: type[files.FileSettings]) -> None:
    """One name per setting in every program, the one the messages use."""
    for field in kind.model_fields:
        assert config.variable(field) == files.env_name(kind, field)


def test_first_found_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert config.settings_file() is None
    system = write(config.config_folder() / ".env", "")
    assert config.settings_file() == system.resolve()
    local = write(tmp_path / "local" / ".env", "")
    monkeypatch.setattr(config, "ENV_FILE", "local/.env")
    assert config.settings_file() == local.resolve()
    variable = write(tmp_path / "variable.env", "")
    monkeypatch.setenv("MAILBOX_MCP_ENV_FILE", str(variable))
    assert config.settings_file() == variable.resolve()
    option = write(tmp_path / "option.env", "")
    assert config.settings_file(option) == option.resolve()


def test_a_named_file_must_exist(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="not found"):
        config.settings_file(tmp_path / "missing.env")
    with pytest.raises(SystemExit, match="missing.env not found"):
        cli.main(["--env-file", str(tmp_path / "missing.env")])


def test_the_options_read_their_defaults_from_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = write(tmp_path / "mcp.env", "MAILBOX_MCP_TRANSPORT=carrier-pigeon\n")
    with pytest.raises(SystemExit):
        cli.main(["--env-file", str(named)])
    err = capsys.readouterr().err
    assert "MAILBOX_MCP_TRANSPORT: " in err
    assert "carrier-pigeon" not in err


def test_an_option_is_checked_as_the_setting_is(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--port", "0"])
    said = capsys.readouterr().err
    assert "MAILBOX_MCP_PORT: Input should be greater than or equal to 1" in said


def test_both_tokens_are_read_from_their_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A container secret: the file a ``_FILE`` setting names holds the
    token, without the blanks around it."""
    service = write(tmp_path / "service_token", " from-a-secret \n")
    bearer = write(tmp_path / "bearer_token", "bearer-from-a-secret\n")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN_FILE", str(service))
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN_FILE", str(bearer))
    found = config.load_settings(TokenSettings, None)
    assert found.service_token is not None and found.bearer_token is not None
    assert found.service_token.get_secret_value() == "from-a-secret"
    assert found.bearer_token.get_secret_value() == "bearer-from-a-secret"


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("empty", "holds no token"),
        ("blanks", "holds no token"),
        ("missing", "cannot be read"),
        ("both", "set MAILBOX_SERVICE_TOKEN or this, not both"),
    ],
)
def test_a_token_file_that_holds_none_is_refused_by_its_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    given: str,
    said: str,
) -> None:
    """An empty file would leave the server without its token unseen. The
    refusal names the setting and never what the file holds."""
    texts = {"empty": "", "blanks": " \n", "both": "secret-in-the-file"}
    path = tmp_path / "service_token"
    if given in texts:
        write(path, texts[given])
    if given == "both":
        monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "secret-in-the-environment")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN_FILE", str(path))
    with pytest.raises(SystemExit):
        cli.main([])
    err = capsys.readouterr().err
    assert "MAILBOX_SERVICE_TOKEN_FILE" in err and said in err
    assert "secret-in" not in err


def test_a_wrong_setting_is_named_with_its_rule_and_not_its_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_PORT", "70123")
    with pytest.raises(SystemExit) as stopped:
        cli.main([])
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert "MAILBOX_MCP_PORT: Input should be less than or equal to 65535" in err
    assert "70123" not in err


def test_a_token_file_with_the_mark_of_utf8_in_front(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As PowerShell 5.1 writes a file with ``Out-File -Encoding utf8``."""
    service = tmp_path / "service_token"
    service.write_bytes(b"\xef\xbb\xbffrom-powershell\r\n")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN_FILE", str(service))
    found = config.load_settings(TokenSettings, None)
    assert found.service_token is not None
    assert found.service_token.get_secret_value() == "from-powershell"


def test_a_relative_token_file_counts_from_the_settings_file(tmp_path: Path) -> None:
    folder = tmp_path / "elsewhere"
    write(folder / "token.txt", "token-beside-the-settings\n")
    write(folder / "bearer.txt", "bearer-beside-the-settings\n")
    named = write(
        folder / "mcp.env",
        "MAILBOX_SERVICE_TOKEN_FILE=token.txt\n"
        "MAILBOX_MCP_BEARER_TOKEN_FILE=bearer.txt\n",
    )
    found = config.load_settings(TokenSettings, config.settings_file(named))
    assert found.service_token is not None and found.bearer_token is not None
    assert found.service_token.get_secret_value() == "token-beside-the-settings"
    assert found.bearer_token.get_secret_value() == "bearer-beside-the-settings"


def test_an_absolute_token_file_stays_as_it_is(tmp_path: Path) -> None:
    token = write(tmp_path / "secrets" / "token", "absolute-token\n")
    named = write(
        tmp_path / "conf" / "mcp.env", f"MAILBOX_SERVICE_TOKEN_FILE={token}\n"
    )
    found = config.load_settings(TokenSettings, config.settings_file(named))
    assert found.service_token is not None
    assert found.service_token.get_secret_value() == "absolute-token"


@pytest.mark.parametrize("token", ["mbx_a", " mbx_a", "mbx_a\r\n"])
def test_a_service_token_pasted_with_a_line_break(
    monkeypatch: pytest.MonkeyPatch, token: str
) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", token)
    found = config.load_settings(TokenSettings, None).service_token
    assert found is not None and found.get_secret_value() == "mbx_a"


def test_no_folder_and_no_address_unless_set() -> None:
    found = config.load_settings(TokenSettings, None)
    assert (found.attach_dirs, found.attach_urls) == ([], [])


def test_the_folders_are_resolved_each_once_in_their_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("out", "more"):
        (tmp_path / name).mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIRS", "more, out,more,")
    found = config.load_settings(TokenSettings, None).attach_dirs
    assert found == [(tmp_path / "more").resolve(), (tmp_path / "out").resolve()]


def test_an_empty_folder_setting_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIRS", "")
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_URLS", "")
    found = config.load_settings(TokenSettings, None)
    assert (found.attach_dirs, found.attach_urls) == ([], [])


def test_the_old_setting_of_one_folder_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIR", str(tmp_path))
    assert config.load_settings(TokenSettings, None).attach_dirs == []


def test_each_relative_folder_counts_from_the_settings_file(tmp_path: Path) -> None:
    folder = tmp_path / "elsewhere"
    for name in ("outgoing", "more"):
        (folder / name).mkdir(parents=True)
    absolute = tmp_path / "absolute"
    absolute.mkdir()
    named = write(
        folder / "mcp.env", f"MAILBOX_MCP_ATTACH_DIRS=outgoing,{absolute},more\n"
    )
    found = config.load_settings(TokenSettings, config.settings_file(named))
    assert found.attach_dirs == [
        (folder / "outgoing").resolve(),
        absolute.resolve(),
        (folder / "more").resolve(),
    ]


# Each line of a settings file as the scheme of list settings writes it,
# and the folders it names, made below a temporary folder: {d} is it, with
# the separator of this system. Measured with python-dotenv on 2026-12-01.
LINES = {
    "plain": ("{d}a,{d}b", ["a", "b"]),
    "blanks in a name": ("{d}a,{d}Program Files", ["a", "Program Files"]),
    "an apostrophe": ("{d}John's files,{d}b", ["John's files", "b"]),
    "a comma, quoted, not first": ('{d}b,"{d}Mueller, Hans"', ["b", "Mueller, Hans"]),
    "the whole value in single quotes": (
        "'\"{d}new, x\",{d}b'",
        ["new, x", "b"],
    ),
    "a double quote, doubled": ('{d}b,"{d}a ""q"", c"', ["b", 'a "q", c']),
}


@pytest.mark.parametrize("line", LINES)
def test_a_line_of_folders_in_a_settings_file(tmp_path: Path, line: str) -> None:
    written, names = LINES[line]
    if '"' in "".join(names) and sys.platform == "win32":
        pytest.skip("Windows allows no double quote in a name")
    base = tmp_path / "f"
    for name in names:
        (base / name).mkdir(parents=True)
    value = written.format(d=f"{base}{os.sep}")
    named = write(tmp_path / "mcp.env", f"MAILBOX_MCP_ATTACH_DIRS={value}\n")
    found = config.load_settings(TokenSettings, config.settings_file(named)).attach_dirs
    assert found == [(base / name).resolve() for name in names]


def test_forward_slashes_name_a_folder_on_every_system(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    named = write(
        tmp_path / "mcp.env",
        f"MAILBOX_MCP_ATTACH_DIRS={(tmp_path / 'a').as_posix()}\n",
    )
    found = config.load_settings(TokenSettings, config.settings_file(named)).attach_dirs
    assert found == [(tmp_path / "a").resolve()]


def test_a_value_in_double_quotes_with_a_backslash_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """dotenv makes \\t a tab and \\n a line break in a value written in
    double quotes. The start says so, not that no such folder exists."""
    named = write(tmp_path / "mcp.env", 'MAILBOX_MCP_ATTACH_DIRS="out\\temp\\new"\n')
    monkeypatch.setenv("MAILBOX_MCP_ENV_FILE", str(named))
    with pytest.raises(SystemExit):
        cli.main([])
    err = capsys.readouterr().err
    assert "MAILBOX_MCP_ATTACH_DIRS: " in err
    assert "without double quotes around the whole value" in err


def test_a_line_that_starts_quoted_and_goes_on_is_not_read(tmp_path: Path) -> None:
    """dotenv cannot read it, and the setting is then missing: the reason
    the scheme puts a quoted folder after another."""
    named = write(
        tmp_path / "mcp.env", f'MAILBOX_MCP_ATTACH_DIRS="{tmp_path}, x",{tmp_path}\n'
    )
    assert (
        config.load_settings(TokenSettings, config.settings_file(named)).attach_dirs
        == []
    )


@pytest.mark.parametrize("given", ["missing", "file", "home", "root"])
def test_a_folder_that_holds_too_much_or_none_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    given: str,
) -> None:
    """One entry wrong stops the start. The refusal names the setting and
    the entry's number, never the folder."""
    write(tmp_path / "a-file", "x")
    (tmp_path / "fine").mkdir()
    paths = {
        "missing": str(tmp_path / "missing"),
        "file": str(tmp_path / "a-file"),
        "home": "~",
        "root": Path(tmp_path.anchor).as_posix(),
    }
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_DIRS", f"{tmp_path / 'fine'},{paths[given]}")
    with pytest.raises(SystemExit):
        cli.main([])
    err = capsys.readouterr().err
    assert "MAILBOX_MCP_ATTACH_DIRS: " in err
    assert "folder 2" in err
    assert str(tmp_path) not in err


def test_a_folder_that_holds_the_home_folder_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "users" / "someone"
    (home / "outgoing").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    found = config.load_settings(
        TokenSettings, None, attach_dirs=[str(home / "outgoing")]
    )
    assert found.attach_dirs == [(home / "outgoing").resolve()]
    with pytest.raises(ValueError, match="folder 1: a folder of its own") as caught:
        config.load_settings(TokenSettings, None, attach_dirs=[str(tmp_path / "users")])
    assert str(tmp_path) not in str(caught.value)


def test_the_addresses_are_taken_apart() -> None:
    found = config.load_settings(
        TokenSettings,
        None,
        attach_urls="https://Files.example.org/shared/, http://127.0.0.1:8080/v1/links",
    )
    assert found.attach_addresses == (
        addresses.FetchAddress("https", "files.example.org", 443, ("shared",)),
        addresses.FetchAddress("http", "127.0.0.1", 8080, ("v1", "links")),
    )


@pytest.mark.parametrize(
    "value",
    [
        "ftp://files.example.org/",
        "files.example.org/shared",
        "https:///shared",
        "https://user@files.example.org/",
        "https://files.example.org/shared?key=1",
        "https://files.example.org/shared#part",
        "https://files.example.org/a/../b",
        "https://files.example.org/a/%2e%2e/b",
        "https://files.example.org/a%5Cb",
        "https://files.example.org/a%2525b",
        "https://files.example.org/a%2Fb",
        "https://files.example.org/a//b",
        "https://files.example.org:99999/",
        "https://files.example.org/a b",
        "http://files.example.org/",
    ],
)
def test_an_address_is_refused_by_its_rule(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_ATTACH_URLS", f"https://ok.example.org/,{value}")
    with pytest.raises(SystemExit):
        cli.main([])
    err = capsys.readouterr().err
    assert "MAILBOX_MCP_ATTACH_URLS: " in err
    assert value not in err


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "localhost"])
def test_http_only_for_this_machine(host: str) -> None:
    found = config.load_settings(
        TokenSettings, None, attach_urls=f"http://{host}:8080/v1/links/"
    )
    assert found.attach_addresses[0].scheme == "http"


@pytest.mark.parametrize(
    "kind",
    [TokenSettings, PassthroughSettings, OAuthSettings],
    ids=lambda k: k.__name__,
)
def test_every_path_of_a_program_counts_from_its_settings_file(
    kind: type[Base], tmp_path: Path
) -> None:
    """Taken from the fields, so a new one is not forgotten."""
    folder = tmp_path / "elsewhere"
    names = [
        name
        for name, field in kind.model_fields.items()
        if "Path" in str(field.annotation)
    ]
    assert bool(names) is (kind is TokenSettings)
    lines = "".join(f"{config.variable(name)}=here\n" for name in names)
    named = write(folder / "mcp.env", lines)
    moved = config._rebased(kind, config.settings_file(named), {})
    assert len(moved) == len(names)
    for value in moved.values():
        [found] = value if isinstance(value, list) else [value]
        assert Path(found).resolve() == (folder / "here").resolve()
