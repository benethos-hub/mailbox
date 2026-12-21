"""Which ``source`` is a URL and which a path: a URL has a scheme and
``//``, a name with a colon is a path, and ``file:`` is refused before
either is tried."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from benethos_mailbox_mcp.attach import sources
from benethos_mailbox_mcp.errors import ToolError


async def refused(source: str) -> str:
    with pytest.raises(ToolError) as caught:
        await sources.read(source, "report.pdf", 100)
    return str(caught.value)


@pytest.mark.skipif(sys.platform == "win32", reason="no colon in a Windows name")
async def test_a_name_with_a_colon_is_read_from_the_folder(folder: Path) -> None:
    (folder / "notes:v2.txt").write_bytes(b"v2")
    assert await sources.read("notes:v2.txt", "notes.txt", 100) == b"v2"


@pytest.mark.usefixtures("folder")
@pytest.mark.parametrize("source", ["notes:v2.txt", "C:x"])
async def test_a_colon_without_slashes_is_no_url(source: str) -> None:
    assert "there is no file of that name in the folders" in await refused(source)


@pytest.mark.usefixtures("folder")
@pytest.mark.parametrize(
    ("source", "said"),
    [
        ("https://files.example.org/a.pdf", "fetches no URL"),
        ("HTTP://files.example.org/a.pdf", "fetches no URL"),
        ("file:///etc/hosts", "a file: URL is not read"),
        ("file:hosts", "a file: URL is not read"),
    ],
)
async def test_a_url_and_a_file_url_are_told_apart(source: str, said: str) -> None:
    assert said in await refused(source)
