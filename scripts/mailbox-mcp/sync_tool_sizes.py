"""Write the size of every tool definition of the MCP server into its docs.

Every client loads the definitions of all tools in every session, whether
it calls a tool or not. This counts each one as the server lists it in
``tools/list``, from the catalogue of each program, which
``docs/mailbox-mcp/mcp-tools-<program>.json`` records as well. It writes
each program's table between the two markers of
``docs/mailbox-mcp/tool-sizes/<program>.md``, the three totals between the
markers of docs/mailbox-mcp/TOOL-SIZES.md and each program's total into
the MCP server's README. A new or changed tool needs it run again:

    uv run python scripts/mailbox-mcp/sync_tool_sizes.py

The characters are the number the server sends and tests/test_tool_sizes.py
holds. The tokens beside them are an estimate, the characters divided by
four, and no count by any model's tokenizer. Nothing else in any of the
files changes.
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
DOCS = ROOT / "docs" / "mailbox-mcp"
SIZES_DOC = DOCS / "TOOL-SIZES.md"
SIZES_DIR = DOCS / "tool-sizes"
README = ROOT / "packages" / "mailbox-mcp" / "README.md"
COMMAND = "uv run python scripts/mailbox-mcp/sync_tool_sizes.py"

# The programs, in the order the docs name them.
PROGRAMS = ("token", "passthrough", "oauth")

# The table of one program, in its own file.
START = "<!-- tool-sizes: written by scripts/mailbox-mcp/sync_tool_sizes.py -->"
END = "<!-- /tool-sizes -->"
# The totals of every program, in the overview.
TOTALS_START = (
    "<!-- tool-sizes-totals: written by scripts/mailbox-mcp/sync_tool_sizes.py -->"
)
TOTALS_END = "<!-- /tool-sizes-totals -->"

# The README's line on one program's total, its numbers written by this
# script.
TOTAL = re.compile(
    r"- `(?P<program>[a-z]+)`: \d+ tool definitions, [\d,]+ characters, "
    r"about [\d,]+ tokens"
)

# Characters per token of the estimate, a rule of thumb for English text.
CHARS_PER_TOKEN = 4

Servers = dict[str, Any]


def estimate(characters: int) -> int:
    """The tokens the estimate gives for ``characters``."""
    return round(characters / CHARS_PER_TOKEN)


def program_doc(program: str, folder: Path = SIZES_DIR) -> Path:
    """The file of ``program``'s table."""
    return folder / f"{program}.md"


def catalogue(program: str = "token") -> Any:
    """The server that lists every tool, without a service or a token, as
    ``program`` lists them with ``--list-tools``."""
    from benethos_mailbox_mcp.cli import options
    from benethos_mailbox_mcp.serving import build_catalogue

    if program not in PROGRAMS:
        raise ValueError(f"no program {program!r}")
    return build_catalogue(per_caller=options.PROGRAMS[program].per_caller)


def catalogues() -> Servers:
    """The catalogue of every program."""
    return {program: catalogue(program) for program in PROGRAMS}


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
    """One program's table and its totals, between the two markers."""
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


def totals_block(servers: Servers) -> str:
    """Every program's total and the link to its table, between the
    markers of the overview."""
    lines = [
        TOTALS_START,
        "",
        "| Program | Tools | Characters | Tokens, estimated |",
        "|---------|------:|------------:|------------------:|",
    ]
    for program, server in servers.items():
        rows = sizes(server)
        total = sum(size for _, _, size in rows)
        lines.append(
            f"| [`{program}`](tool-sizes/{program}.md) | {len(rows)} | "
            f"{_n(total)} | {_n(estimate(total))} |"
        )
    lines += ["", TOTALS_END]
    return "\n".join(lines)


def total_line(program: str, server: Any) -> str:
    """The README's line on ``program``'s total, with the numbers of its
    table."""
    rows = sizes(server)
    total = sum(size for _, _, size in rows)
    return (
        f"- `{program}`: {len(rows)} tool definitions, {_n(total)} characters, "
        f"about {_n(estimate(total))} tokens"
    )


def _around(text: str, marker: str, name: str) -> tuple[str, str]:
    """What stands before and after ``marker``, which must stand once."""
    count = text.count(marker)
    if count != 1:
        raise ValueError(f"{name}: {count} of {marker!r}, expected one")
    head, tail = text.split(marker, 1)
    return head, tail


def _between(text: str, start: str, end: str, new: str, name: str) -> str:
    head, rest = _around(text, start, name)
    _, tail = _around(rest, end, name)
    return head + new + tail


def synced_table(text: str, server: Any, name: str = "the table") -> str:
    """``text`` with one program's table written anew."""
    return _between(text, START, END, block(server), name)


def synced_doc(text: str, servers: Servers) -> str:
    """The overview ``text`` with the totals of every program written anew."""
    return _between(
        text, TOTALS_START, TOTALS_END, totals_block(servers), "TOOL-SIZES.md"
    )


def synced_readme(text: str, servers: Servers) -> str:
    """``text`` with the numbers of each program's line written anew."""
    for program, server in servers.items():
        found = [m for m in TOTAL.finditer(text) if m["program"] == program]
        if len(found) != 1:
            raise ValueError(
                f"README: {len(found)} lines on the total of {program}, expected one"
            )
        [match] = found
        text = text[: match.start()] + total_line(program, server) + text[match.end() :]
    return text


def write(
    doc: Path = SIZES_DOC,
    readme: Path = README,
    servers: Servers | None = None,
    folder: Path = SIZES_DIR,
) -> bool:
    """Bring every file up to date. True when any changed.

    Every new text is built before any is written, so a README whose
    lines no longer fit leaves the tables as they were.
    """
    servers = servers or catalogues()
    planned = []
    for program, server in servers.items():
        path = program_doc(program, folder)
        before = path.read_text(encoding="utf-8")
        planned.append((path, before, synced_table(before, server, path.name)))
    before = doc.read_text(encoding="utf-8")
    planned.append((doc, before, synced_doc(before, servers)))
    before = readme.read_text(encoding="utf-8")
    planned.append((readme, before, synced_readme(before, servers)))
    changed = False
    for path, before, after in planned:
        if after != before:
            path.write_text(after, encoding="utf-8", newline="\n")
            changed = True
    return changed


if __name__ == "__main__":
    state = "updated" if write() else "already up to date"
    print(f"tool sizes: {state}", file=sys.stderr)
