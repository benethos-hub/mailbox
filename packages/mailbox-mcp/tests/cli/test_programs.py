"""The three programs of the command: the program named first, the
token program without one, each with its own options, and a setting of
another program refused by its name, never its value."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.cli import options
from benethos_mailbox_mcp.programs.oauth import OAuthSettings
from benethos_mailbox_mcp.programs.passthrough import PassthroughSettings
from benethos_mailbox_mcp.programs.token import TokenSettings
from benethos_mailbox_mcp.settings import Base


def _started(monkeypatch: pytest.MonkeyPatch, program: str) -> list[Base]:
    """The settings ``program`` would start with, nothing started."""
    found: list[Base] = []
    started = dataclasses.replace(options.PROGRAMS[program], serve=found.append)
    monkeypatch.setitem(options.PROGRAMS, program, started)
    return found


@pytest.mark.parametrize(
    ("argv", "program", "rest"),
    [
        ([], "token", []),
        (["--port", "9000"], "token", ["--port", "9000"]),
        (["token", "--port", "9000"], "token", ["--port", "9000"]),
        (["passthrough"], "passthrough", []),
        (["oauth", "--host", "0.0.0.0"], "oauth", ["--host", "0.0.0.0"]),
    ],
)
def test_the_program_is_named_first_else_it_is_token(
    argv: list[str], program: str, rest: list[str]
) -> None:
    assert options.split(argv) == (program, rest)


@pytest.mark.parametrize(
    "argv",
    [
        # The forms the README, the registry entry, the bundle and the
        # live checks use, from before the programs.
        [],
        ["--transport", "stdio"],
        ["--transport", "streamable-http"],
        ["--transport", "streamable-http", "--port", "9000"],
        ["--attach-dir", "{folder}"],
    ],
)
def test_a_command_from_before_the_programs_starts_the_token_program(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, argv: list[str]
) -> None:
    argv = [each.format(folder=tmp_path) for each in argv]
    found = _started(monkeypatch, "token")
    cli.main(argv)
    cli.main(["token", *argv])
    bare, named = found
    assert isinstance(bare, TokenSettings)
    assert bare.model_dump() == named.model_dump()


@pytest.mark.parametrize(
    ("program", "kind"),
    [
        ("token", TokenSettings),
        ("passthrough", PassthroughSettings),
        ("oauth", OAuthSettings),
    ],
)
def test_each_program_starts_with_its_own_settings(
    monkeypatch: pytest.MonkeyPatch, program: str, kind: type[Base]
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_PUBLIC_URL", "https://mcp.example.org/mcp")
    monkeypatch.setenv("MAILBOX_MCP_AUTHORIZATION_SERVER", "https://auth.example.org")
    if program != "oauth":
        monkeypatch.delenv("MAILBOX_MCP_PUBLIC_URL")
        monkeypatch.delenv("MAILBOX_MCP_AUTHORIZATION_SERVER")
    found = _started(monkeypatch, program)
    cli.main([program])
    [settings] = found
    assert type(settings) is kind


@pytest.mark.parametrize("option", ["--transport", "--attach-dir", "--list-tools"])
@pytest.mark.parametrize("program", ["passthrough", "oauth"])
def test_an_option_of_the_token_program_alone_is_refused(
    capsys: pytest.CaptureFixture[str], program: str, option: str
) -> None:
    with pytest.raises(SystemExit):
        cli.main([program, option, "stdio"])
    assert f"unrecognized arguments: {option}" in capsys.readouterr().err


def test_the_help_names_the_three_programs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    said = capsys.readouterr().out
    for program in ("token", "passthrough", "oauth"):
        assert f"  {program} " in said


def test_a_setting_of_another_program_in_the_file_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """In the settings file as in the environment, by the name alone."""
    found = _started(monkeypatch, "passthrough")
    named = tmp_path / "mcp.env"
    named.write_text(
        "MAILBOX_SERVICE_TOKEN=from-the-file\n",  # pragma: allowlist secret
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough", "--env-file", str(named)])
    said = str(caught.value)
    assert "MAILBOX_SERVICE_TOKEN is a setting of the token program" in said
    assert "benethos-mailbox-mcp token" in said
    assert "from-the-file" not in said
    assert found == []


def test_a_setting_no_program_has_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An old or mistyped name under MAILBOX_MCP_ stops no program."""
    monkeypatch.setenv("MAILBOX_MCP_NO_SUCH_SETTING", "anything")
    found = _started(monkeypatch, "passthrough")
    cli.main(["passthrough"])
    assert len(found) == 1


def test_a_setting_every_program_has_is_taken_by_each(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_PORT", "9001")
    monkeypatch.setenv("MAILBOX_SERVICE_URL", "https://mail.example.org")
    for program in ("token", "passthrough"):
        found = _started(monkeypatch, program)
        cli.main([program])
        assert found[0].port == 9001


ADDRESSES = {
    "MAILBOX_MCP_PUBLIC_URL": "https://mcp.example.org/mcp",
    "MAILBOX_MCP_AUTHORIZATION_SERVER": "https://auth.example.org",
}


@pytest.mark.parametrize("program", ["token", "passthrough", "oauth"])
@pytest.mark.parametrize(
    ("callers", "named"),
    [("fixed", "token"), ("passthrough", "passthrough"), ("oauth", "oauth")],
)
def test_the_old_setting_of_the_way_starts_only_the_program_it_names(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    program: str,
    callers: str,
    named: str,
) -> None:
    """The way it named, as a program: that one starts with a warning,
    another stops before its settings are read, and says which to
    start."""
    monkeypatch.setenv("MAILBOX_MCP_CALLERS", callers)
    if program == "oauth":
        for name, value in ADDRESSES.items():
            monkeypatch.setenv(name, value)
    found = _started(monkeypatch, program)
    if named == program:
        cli.main([program])
        assert len(found) == 1
        assert "MAILBOX_MCP_CALLERS is no setting any more" in caplog.text
        return
    with pytest.raises(SystemExit) as caught:
        cli.main([program])
    said = str(caught.value)
    assert f"MAILBOX_MCP_CALLERS names the {named} program" in said
    assert f"start benethos-mailbox-mcp {named}, and unset" in said
    assert found == []


def test_an_old_setting_of_the_way_no_program_has_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """By the name of the setting, never the value."""
    monkeypatch.setenv("MAILBOX_MCP_CALLERS", "no-such-way")
    found = _started(monkeypatch, "token")
    with pytest.raises(SystemExit) as caught:
        cli.main([])
    said = str(caught.value)
    assert "MAILBOX_MCP_CALLERS is no setting any more" in said
    assert "benethos-mailbox-mcp passthrough" in said
    assert "no-such-way" not in said
    assert found == []


def test_the_old_setting_of_the_way_comes_before_a_mistake_in_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An installation from before the programs learns the program to
    start first, not a setting the wrong program cannot take."""
    monkeypatch.setenv("MAILBOX_MCP_CALLERS", "fixed")
    monkeypatch.setenv("MAILBOX_MCP_TRANSPORT", "stdio")
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough"])
    assert "MAILBOX_MCP_CALLERS names the token program" in str(caught.value)
