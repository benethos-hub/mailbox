"""Write the size of every tool definition of the MCP server into its docs.

Every client loads the definitions of all tools in every session, whether
it calls a tool or not. This counts each one as the server lists it in
``tools/list``, from the catalogue that ``docs/mailbox-mcp/mcp-tools.json``
records as well, and writes the table between the two markers in
docs/mailbox-mcp/TOOL-SIZES.md and the total into the MCP server's README.
A new or changed tool needs it run again:

    uv run python scripts/mailbox-mcp/sync_tool_sizes.py

The characters are the number the server sends and tests/test_tool_sizes.py
holds. The tokens beside them are an estimate, the characters divided by
four, and no count by any model's tokenizer. Nothing else in either file
changes.
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
SIZES_DOC = ROOT / "docs" / "mailbox-mcp" / "TOOL-SIZES.md"
README = ROOT / "packages" / "mailbox-mcp" / "README.md"
COMMAND = "uv run python scripts/mailbox-mcp/sync_tool_sizes.py"

START = "<!-- tool-sizes: written by scripts/mailbox-mcp/sync_tool_sizes.py -->"
END = "<!-- /tool-sizes -->"

# The README's sentence on the total, its numbers written by this script.
TOTAL = re.compile(
    r"The \d+ tool definitions come to [\d,]+ characters, about [\d,]+ tokens"
)

# Characters per token of the estimate, a rule of thumb for English text.
CHARS_PER_TOKEN = 4


def estimate(characters: int) -> int:
    """The tokens the estimate gives for ``characters``."""
    return round(characters / CHARS_PER_TOKEN)


def catalogue() -> Any:
    """The server that lists every tool, without a service or a token."""
    from benethos_mailbox_mcp.serving import build_catalogue

    return build_catalogue()


def _size(entry: Any) -> int:
    """The characters of one entry of a list, as the server writes it."""
    return len(entry.model_dump_json(by_alias=True, exclude_none=True))


def sizes(server: Any) -> list[tuple[str, int, int]]:
    """Every tool in listing order: name, description, whole definition."""
    return [
        (t.name, len(t.description or ""), _size(t))
        for t in asyncio.run(server.list_tools())
    ]


def _n(value: int) -> str:
    return f"{value:,}"


def block(server: Any) -> str:
    """The table and its totals, between the two markers."""
    rows = sizes(server)
    total = sum(size for _, _, size in rows)
    lines = [
        START,
        "",
        "| Tool | Description | Definition | Tokens, estimated |",
        "|------|------------:|-----------:|------------------:|",
        *(
            f"| `{name}` | {_n(desc)} | {_n(size)} | {_n(estimate(size))} |"
            for name, desc, size in rows
        ),
        f"| **{len(rows)} tools** | {_n(sum(d for _, d, _ in rows))} | "
        f"**{_n(total)}** | **{_n(estimate(total))}** |",
        "",
        END,
    ]
    return "\n".join(lines)


def total_sentence(server: Any) -> str:
    """The README's sentence on the total, with the numbers of the table."""
    rows = sizes(server)
    total = sum(size for _, _, size in rows)
    return (
        f"The {len(rows)} tool definitions come to {_n(total)} characters, "
        f"about {_n(estimate(total))} tokens"
    )


def _around(text: str, marker: str) -> tuple[str, str]:
    """What stands before and after ``marker``, which must stand once."""
    count = text.count(marker)
    if count != 1:
        raise ValueError(f"TOOL-SIZES.md: {count} of {marker!r}, expected one")
    head, tail = text.split(marker, 1)
    return head, tail


def synced_doc(text: str, server: Any) -> str:
    """``text`` with the block between the markers written anew."""
    head, rest = _around(text, START)
    _, tail = _around(rest, END)
    return head + block(server) + tail


def synced_readme(text: str, server: Any) -> str:
    """``text`` with the numbers of the total sentence written anew."""
    new, count = TOTAL.subn(total_sentence(server), text)
    if count != 1:
        raise ValueError(f"README: {count} sentences on the total, expected one")
    return new


def write(doc: Path = SIZES_DOC, readme: Path = README, server: Any = None) -> bool:
    """Bring both files up to date. True when either changed.

    Both new texts are built before either is written, so a README whose
    sentence no longer fits leaves the table as it was.
    """
    server = server or catalogue()
    planned = []
    for path, sync in ((doc, synced_doc), (readme, synced_readme)):
        before = path.read_text(encoding="utf-8")
        planned.append((path, before, sync(before, server)))
    changed = False
    for path, before, after in planned:
        if after != before:
            path.write_text(after, encoding="utf-8", newline="\n")
            changed = True
    return changed


if __name__ == "__main__":
    state = "updated" if write() else "already up to date"
    print(f"tool sizes: {state}", file=sys.stderr)
