"""The tools as a client lists them, checked in so a change to a tool's
description, schema or hints shows in review: one record per program,
docs/mailbox-mcp/mcp-tools-<program>.json, each written by that program's
``--list-tools`` and held to it here."""

from __future__ import annotations

import json

import pytest

from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.serving import catalogue
from benethos_mailbox_mcp.tools import BY_URL, TOOLS

from .repository_helpers import ROOT

PROGRAMS = ("token", "passthrough", "oauth")


def record(program: str) -> str:
    path = ROOT / "docs" / "mailbox-mcp" / f"mcp-tools-{program}.json"
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("program", PROGRAMS)
def test_each_record_is_what_its_program_lists(
    program: str, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main([program, "--list-tools"])
    assert capsys.readouterr().out == record(program), (
        f"docs/mailbox-mcp/mcp-tools-{program}.json is stale, regenerate it "
        f"with `uv run benethos-mailbox-mcp {program} --list-tools > "
        f"docs/mailbox-mcp/mcp-tools-{program}.json`"
    )


def test_the_bare_command_lists_the_token_programs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli.main(["--list-tools"])
    assert capsys.readouterr().out == record("token")


async def test_it_holds_every_tool_with_its_hints() -> None:
    listed = json.loads(await catalogue.tools_json())
    assert [tool["name"] for tool in listed] == [tool.fn.__name__ for tool in TOOLS]
    assert all("readOnlyHint" in tool["annotations"] for tool in listed)


@pytest.mark.parametrize("program", ["passthrough", "oauth"])
def test_only_the_words_of_a_path_differ_from_the_token_programs(
    program: str,
) -> None:
    """Each text of the token program on a path stands in its record and
    none in this program's, and the two differ in nothing but those
    texts."""
    token = record("token")
    own = record(program)
    for said, instead in BY_URL.items():
        assert said in token, said
        assert said not in own, said
        assert instead in own, instead
        token = token.replace(said, instead)
    assert token == own
    assert "path" not in own.replace("keep_attachments", "")
