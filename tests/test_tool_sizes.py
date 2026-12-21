"""The size of every tool definition in the docs, held to what each
program of the MCP server lists.

scripts/mailbox-mcp/sync_tool_sizes.py writes each program's table in
docs/mailbox-mcp/tool-sizes/<program>.md, the three totals in
docs/mailbox-mcp/TOOL-SIZES.md and each program's total in the MCP
server's README. These tests fail while any differs from what it would
write. That also catches a new version of ``mcp`` or ``pydantic`` that
writes the schemas differently.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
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
TABLES = {
    program: SYNC.program_doc(program).read_text(encoding="utf-8")
    for program in SYNC.PROGRAMS
}


@pytest.fixture(scope="module")
def servers() -> Any:
    return SYNC.catalogues()


def _rows(text: str) -> list[str]:
    block = text.split(SYNC.START, 1)[1].split(SYNC.END, 1)[0]
    return re.findall(r"^\| `([a-z_]+)` \|", block, flags=re.MULTILINE)


@pytest.mark.parametrize("program", SYNC.PROGRAMS)
def test_each_table_is_what_its_program_lists(program: str, servers: Any) -> None:
    table = TABLES[program]
    assert SYNC.synced_table(table, servers[program]) == table, f"run: {SYNC.COMMAND}"


def test_the_overview_holds_the_total_of_each_table(servers: Any) -> None:
    assert SYNC.synced_doc(DOC, servers) == DOC, f"run: {SYNC.COMMAND}"
    for program in SYNC.PROGRAMS:
        assert f"[`{program}`](tool-sizes/{program}.md)" in DOC


def test_the_readme_states_the_total_of_each_table(servers: Any) -> None:
    assert SYNC.synced_readme(README, servers) == README, f"run: {SYNC.COMMAND}"


@pytest.mark.parametrize("program", SYNC.PROGRAMS)
def test_every_listed_tool_has_one_row_in_the_table_of_its_program(
    program: str, servers: Any
) -> None:
    names = [t.name for t in asyncio.run(servers[program].list_tools())]
    assert _rows(TABLES[program]) == names


@pytest.mark.parametrize("program", SYNC.PROGRAMS)
def test_each_table_names_the_record_of_its_program(program: str, servers: Any) -> None:
    """The record a table names holds what the table counts."""
    record = ROOT / "docs" / "mailbox-mcp" / f"mcp-tools-{program}.json"
    assert f"(../mcp-tools-{program}.json)" in TABLES[program]
    listed = [t["name"] for t in json.loads(record.read_text(encoding="utf-8"))]
    assert listed == _rows(TABLES[program])


def test_the_tables_of_passthrough_and_oauth_count_the_words_of_a_url_alone(
    servers: Any,
) -> None:
    token = {name: size for name, _, size in SYNC.sizes(servers["token"])}
    for program in ("passthrough", "oauth"):
        own = {name: size for name, _, size in SYNC.sizes(servers[program])}
        differ = {name for name in token if token[name] != own[name]}
        assert differ == {"create_draft", "update_draft", "send_message"}


def test_the_tokens_are_the_estimate_and_said_to_be_one() -> None:
    assert SYNC.estimate(27_195) == 6_799
    assert "The tokens are an estimate, the characters divided by four" in DOC
    assert all("Tokens, estimated" in text for text in (DOC, *TABLES.values()))
    assert "by an estimate, the characters divided by four" in README


def _copies(tmp_path: Path) -> tuple[Path, Path, Path]:
    folder = tmp_path / "tool-sizes"
    shutil.copytree(SYNC.SIZES_DIR, folder)
    doc = tmp_path / "TOOL-SIZES.md"
    doc.write_text(DOC, encoding="utf-8", newline="\n")
    readme = tmp_path / "README.md"
    readme.write_text(README, encoding="utf-8", newline="\n")
    return doc, readme, folder


def test_syncing_touches_nothing_but_the_tables_and_the_totals(
    tmp_path: Path, servers: Any
) -> None:
    """Stale copies come back whole, and a second run finds nothing to do."""
    doc, readme, folder = _copies(tmp_path)
    oauth = SYNC.program_doc("oauth", folder)
    head, rest = TABLES["oauth"].split(SYNC.START, 1)
    _, tail = rest.split(SYNC.END, 1)
    stale_row = "\n| `gone` | 1 | 2 | 3 |\n"
    oauth.write_text(head + SYNC.START + stale_row + SYNC.END + tail, "utf-8")
    doc.write_text(DOC.replace("| 20 |", "| 3 |"), encoding="utf-8")
    stale = SYNC.TOTAL.sub(
        lambda m: (
            f"- `{m['program']}`: 3 tool definitions, 9 characters, about 2 tokens"
        ),
        README,
    )
    readme.write_text(stale, encoding="utf-8")
    assert SYNC.write(doc, readme, servers, folder) is True
    assert oauth.read_text(encoding="utf-8") == TABLES["oauth"]
    assert doc.read_text(encoding="utf-8") == DOC
    assert readme.read_text(encoding="utf-8") == README
    assert SYNC.write(doc, readme, servers, folder) is False
    assert b"\r\n" not in oauth.read_bytes()


def test_a_readme_that_no_longer_fits_leaves_the_tables_alone(
    tmp_path: Path, servers: Any
) -> None:
    doc, readme, folder = _copies(tmp_path)
    token = SYNC.program_doc("token", folder)
    stale = TABLES["token"].replace(SYNC.END, "\n| `gone` | 1 | 2 | 3 |\n" + SYNC.END)
    token.write_text(stale, encoding="utf-8", newline="\n")
    readme.write_text("no total here", encoding="utf-8")
    before = token.read_bytes()
    with pytest.raises(ValueError, match="0 lines on the total of token"):
        SYNC.write(doc, readme, servers, folder)
    assert token.read_bytes() == before


@pytest.mark.parametrize("copies", [0, 2])
def test_the_readme_holds_each_total_once(copies: int, servers: Any) -> None:
    line = "- `oauth`: 3 tool definitions, 9 characters, about 2 tokens\n"
    others = "".join(
        f"- `{p}`: 3 tool definitions, 9 characters, about 2 tokens\n"
        for p in ("token", "passthrough")
    )
    with pytest.raises(ValueError, match=f"{copies} lines on the total of oauth"):
        SYNC.synced_readme(others + line * copies, servers)


@pytest.mark.parametrize("marker", [SYNC.START, SYNC.END])
def test_a_missing_marker_of_a_table_is_named(marker: str, servers: Any) -> None:
    with pytest.raises(ValueError, match="0 of") as caught:
        SYNC.synced_table(TABLES["token"].replace(marker, ""), servers["token"])
    assert marker in str(caught.value)


@pytest.mark.parametrize("marker", [SYNC.TOTALS_START, SYNC.TOTALS_END])
def test_a_missing_marker_of_the_totals_is_named(marker: str, servers: Any) -> None:
    with pytest.raises(ValueError, match="TOOL-SIZES.md: 0 of") as caught:
        SYNC.synced_doc(DOC.replace(marker, ""), servers)
    assert marker in str(caught.value)


def test_a_program_the_server_lacks_is_refused() -> None:
    with pytest.raises(ValueError, match="no program 'other'"):
        SYNC.catalogue("other")
