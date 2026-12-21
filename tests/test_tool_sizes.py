"""The size of every tool definition in the docs, held to what the MCP
server lists.

scripts/mailbox-mcp/sync_tool_sizes.py writes the table in
docs/mailbox-mcp/TOOL-SIZES.md and the total in the MCP server's README,
and a second table of the tools as the programs per caller list them.
These tests fail while either differs from what it would write. That also
catches a new version of ``mcp`` or ``pydantic`` that writes the schemas
differently.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

import pytest

from .repository_helpers import ROOT
from .scripts_helpers import script_module

SYNC = script_module(
    "sync_tool_sizes", ROOT / "scripts" / "mailbox-mcp" / "sync_tool_sizes.py"
)
DOC = SYNC.SIZES_DOC.read_text(encoding="utf-8")
README = SYNC.README.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def server() -> Any:
    return SYNC.catalogue()


def _rows(text: str, start: str = SYNC.START, end: str = SYNC.END) -> list[str]:
    block = text.split(start, 1)[1].split(end, 1)[0]
    return re.findall(r"^\| `([a-z_]+)` \|", block, flags=re.MULTILINE)


def test_the_table_is_what_the_server_lists(server: Any) -> None:
    assert SYNC.synced_doc(DOC, server) == DOC, f"run: {SYNC.COMMAND}"


def test_the_readme_states_the_total_of_the_table(server: Any) -> None:
    assert SYNC.synced_readme(README, server) == README, f"run: {SYNC.COMMAND}"


def test_every_listed_tool_has_one_row(server: Any) -> None:
    names = [t.name for t in asyncio.run(server.list_tools())]
    assert _rows(DOC) == names
    assert _rows(DOC, SYNC.PER_CALLER_START, SYNC.PER_CALLER_END) == names


def test_the_table_per_caller_counts_the_words_of_a_url_alone() -> None:
    per_caller = {name: size for name, _, size in SYNC.sizes(SYNC.catalogue(True))}
    token = {name: size for name, _, size in SYNC.sizes(SYNC.catalogue())}
    differ = {name for name in token if token[name] != per_caller[name]}
    assert differ == {"create_draft", "update_draft", "send_message"}


def test_the_tokens_are_the_estimate_and_said_to_be_one() -> None:
    assert SYNC.estimate(27_195) == 6_799
    assert "The tokens are an estimate, the characters divided by four" in DOC
    assert "Tokens, estimated" in DOC
    assert "by an estimate, the characters divided by four" in README


def test_syncing_touches_nothing_but_the_table_and_the_total(
    tmp_path: Path, server: Any
) -> None:
    """A stale copy comes back whole, and a second run finds nothing to do."""
    head, rest = DOC.split(SYNC.START, 1)
    _, tail = rest.split(SYNC.END, 1)
    doc = tmp_path / "TOOL-SIZES.md"
    stale_row = "\n| `gone` | 1 | 2 | 3 |\n"
    doc.write_text(head + SYNC.START + stale_row + SYNC.END + tail, encoding="utf-8")
    readme = tmp_path / "README.md"
    stale = SYNC.TOTAL.sub(
        "The 3 tool definitions come to 9 characters, about 2 tokens", README
    )
    readme.write_text(stale, encoding="utf-8")
    assert SYNC.write(doc, readme, server) is True
    assert doc.read_text(encoding="utf-8") == DOC
    assert readme.read_text(encoding="utf-8") == README
    assert SYNC.write(doc, readme, server) is False
    assert b"\r\n" not in doc.read_bytes()


def test_a_readme_that_no_longer_fits_leaves_the_table_alone(
    tmp_path: Path, server: Any
) -> None:
    doc = tmp_path / "TOOL-SIZES.md"
    stale = DOC.replace(SYNC.END, "\n| `gone` | 1 | 2 | 3 |\n" + SYNC.END)
    doc.write_text(stale, encoding="utf-8", newline="\n")
    readme = tmp_path / "README.md"
    readme.write_text("no total here", encoding="utf-8")
    before = doc.read_bytes()
    with pytest.raises(ValueError, match="0 sentences"):
        SYNC.write(doc, readme, server)
    assert doc.read_bytes() == before


@pytest.mark.parametrize("copies", [0, 2])
def test_the_readme_holds_the_total_once(copies: int, server: Any) -> None:
    sentence = "The 3 tool definitions come to 9 characters, about 2 tokens. "
    with pytest.raises(ValueError, match=f"{copies} sentences"):
        SYNC.synced_readme(sentence * copies, server)


@pytest.mark.parametrize(
    "marker", [SYNC.START, SYNC.END, SYNC.PER_CALLER_START, SYNC.PER_CALLER_END]
)
def test_a_missing_marker_is_named(marker: str, server: Any) -> None:
    with pytest.raises(ValueError, match="0 of") as caught:
        SYNC.synced_doc(DOC.replace(marker, ""), server)
    assert marker in str(caught.value)
