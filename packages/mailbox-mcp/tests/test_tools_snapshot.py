"""The tools as a client lists them, checked in so a change to a tool's
description, schema or hints shows in review: docs/mailbox-mcp/mcp-tools.json
as the token program lists them, mcp-tools-per-caller.json beside it as
passthrough and oauth list them, which take a file by a URL alone."""

from __future__ import annotations

import json

import anyio
import pytest

from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.serving import catalogue
from benethos_mailbox_mcp.tools import BY_URL, TOOLS

from .repository_helpers import ROOT

COMMITTED = ROOT / "docs" / "mailbox-mcp" / "mcp-tools.json"
PER_CALLER = ROOT / "docs" / "mailbox-mcp" / "mcp-tools-per-caller.json"


async def test_the_committed_tools_are_the_codes() -> None:
    assert COMMITTED.read_text(encoding="utf-8") == await catalogue.tools_json(), (
        "docs/mailbox-mcp/mcp-tools.json is stale, regenerate it with "
        "`uv run benethos-mailbox-mcp --list-tools > docs/mailbox-mcp/mcp-tools.json`"
    )


async def test_the_committed_tools_per_caller_are_the_codes() -> None:
    assert PER_CALLER.read_text(encoding="utf-8") == await catalogue.tools_json(
        per_caller=True
    ), (
        "docs/mailbox-mcp/mcp-tools-per-caller.json is stale, regenerate it with "
        "`uv run benethos-mailbox-mcp passthrough --list-tools > "
        "docs/mailbox-mcp/mcp-tools-per-caller.json`"
    )


async def test_it_holds_every_tool_with_its_hints() -> None:
    listed = json.loads(await catalogue.tools_json())
    assert [tool["name"] for tool in listed] == [tool.fn.__name__ for tool in TOOLS]
    assert all("readOnlyHint" in tool["annotations"] for tool in listed)


async def test_per_caller_only_the_words_of_a_path_differ() -> None:
    """Each text of the token program on a path stands in its list and
    none in the list per caller, and the two lists differ in nothing but
    those texts."""
    token = await catalogue.tools_json()
    per_caller = await catalogue.tools_json(per_caller=True)
    for said, instead in BY_URL.items():
        assert said in token, said
        assert said not in per_caller, said
        assert instead in per_caller, instead
        token = token.replace(said, instead)
    assert token == per_caller
    assert "path" not in per_caller.replace("keep_attachments", "")


def test_list_tools_prints_them_without_a_service(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli.main(["--list-tools"])
    assert capsys.readouterr().out == anyio.run(catalogue.tools_json)


@pytest.mark.parametrize("program", ["passthrough", "oauth"])
def test_passthrough_and_oauth_list_the_same(
    program: str, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main([program, "--list-tools"])
    assert capsys.readouterr().out == PER_CALLER.read_text(encoding="utf-8")
