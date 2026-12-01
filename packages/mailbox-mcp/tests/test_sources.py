"""Files a tool attaches by ``source``: read from the one folder the
operator allowed, and nothing else. No answer names the folder."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from benethos_mailbox_mcp import sources
from benethos_mailbox_mcp.errors import ToolError

NOTHING = "Nothing was saved or sent."


@pytest.fixture
def folder(tmp_path: Path) -> Iterator[Path]:
    """The folder files are read from, allowed for the test."""
    found = (tmp_path / "outgoing").resolve()
    found.mkdir()
    with sources.allowing(sources.Allowed(folder=found)):
        yield found


async def refused(source: str, left: int = sources.MAX_BYTES) -> str:
    """What the model reads when ``source`` is refused."""
    with pytest.raises(ToolError) as caught:
        await sources.read(source, "report.pdf", left)
    said = str(caught.value)
    assert said.startswith("report.pdf: ") and said.endswith(NOTHING), said
    return said


async def test_a_file_in_the_folder_by_a_relative_path(folder: Path) -> None:
    (folder / "sub").mkdir()
    (folder / "sub" / "report.pdf").write_bytes(b"%PDF-1.7")
    assert await sources.read("sub/report.pdf", "report.pdf", 100) == b"%PDF-1.7"


async def test_a_file_in_the_folder_by_its_absolute_path(folder: Path) -> None:
    (folder / "report.pdf").write_bytes(b"%PDF-1.7")
    found = await sources.read(str(folder / "report.pdf"), "report.pdf", 100)
    assert found == b"%PDF-1.7"


async def test_a_dot_file_in_the_folder_is_read(folder: Path) -> None:
    """The folder is the bound, not the name."""
    (folder / ".env").write_bytes(b"A=1\n")
    assert await sources.read(".env", "settings.env", 100) == b"A=1\n"


async def test_outside_reads_the_same_whether_the_file_exists(
    folder: Path, tmp_path: Path
) -> None:
    (tmp_path / "secret.txt").write_bytes(b"secret")
    there = await refused(str(tmp_path / "secret.txt"))
    missing = await refused(str(tmp_path / "missing.txt"))
    upward = await refused("../secret.txt")
    assert there == missing == upward
    assert "outside the folder" in there
    for said in (there, missing, upward):
        assert str(folder) not in said and str(tmp_path) not in said


@pytest.mark.skipif(sys.platform == "win32", reason="links need rights on Windows")
async def test_a_link_out_of_the_folder_is_outside(
    folder: Path, tmp_path: Path
) -> None:
    (tmp_path / "secret.txt").write_bytes(b"secret")
    os.symlink(tmp_path / "secret.txt", folder / "link.txt")
    assert "outside the folder" in await refused("link.txt")


@pytest.mark.parametrize(
    "source",
    [
        "\\\\host\\share\\report.pdf",
        "//host/share/report.pdf",
        "\\/host/share/report.pdf",
        "\\??\\C:\\report.pdf",
        "\\\\?\\C:\\report.pdf",
        "\\\\.\\pipe\\report",
    ],
)
async def test_a_network_path_is_refused_as_text(
    folder: Path, source: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refused before anything touches the file system, on every
    platform."""

    def touched(*_: object) -> None:
        raise AssertionError("the file system was asked")

    monkeypatch.setattr(Path, "resolve", touched)
    monkeypatch.setattr(os, "open", touched)
    assert "a network path is not read" in await refused(source)


@pytest.mark.parametrize("source", ["file:///etc/passwd", "FILE:report.pdf"])
async def test_a_file_url_is_refused(folder: Path, source: str) -> None:
    assert "a file: URL is not read" in await refused(source)


async def test_no_file_of_that_name(folder: Path) -> None:
    (folder / "sub").mkdir()
    for source in ("missing.pdf", "sub", "."):
        assert "no file of that name" in await refused(source)


async def test_an_empty_file(folder: Path) -> None:
    (folder / "empty.pdf").write_bytes(b"")
    assert "the file is empty" in await refused("empty.pdf")


async def test_a_file_larger_than_what_is_left(folder: Path) -> None:
    (folder / "report.pdf").write_bytes(b"x" * 2048)
    said = await refused("report.pdf", left=1024)
    assert "2048 bytes is more than the 1024 bytes left of the 25 MiB" in said
    (folder / "large.pdf").write_bytes(b"x" * 3 * 1024 * 1024)
    said = await refused("large.pdf", left=2 * 1024 * 1024)
    assert "3.0 MiB is more than the 2.0 MiB left of the 25 MiB" in said


async def test_what_the_system_refuses_is_an_answer(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (folder / "report.pdf").write_bytes(b"x")

    def locked(*_: object) -> int:
        raise PermissionError(13, "denied", str(folder / "report.pdf"))

    monkeypatch.setattr(os, "open", locked)
    said = await refused("report.pdf")
    assert "the system refused to read it. Try again later" in said
    assert str(folder) not in said and "denied" not in said


async def test_without_the_folder_setting_no_path_is_read(tmp_path: Path) -> None:
    (tmp_path / "report.pdf").write_bytes(b"x")
    said = await refused(str(tmp_path / "report.pdf"))
    assert "MAILBOX_MCP_ATTACH_DIR is not set" in said
    assert "as data" in said


async def test_the_log_names_the_bytes_alone(
    folder: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (folder / "report.pdf").write_bytes(b"%PDF-1.7")
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        await sources.read("report.pdf", "report.pdf", 100)
    [line] = [r.getMessage() for r in caplog.records]
    assert line == "attached a file read from disk: 8 bytes"


def test_the_start_says_whether_a_folder_is_set(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        sources.started(sources.Allowed())
        sources.started(sources.Allowed(folder=tmp_path))
    said = [r.getMessage() for r in caplog.records]
    assert said == [
        "files to attach: no path is read",
        "files to attach: read from the folder of MAILBOX_MCP_ATTACH_DIR",
    ]
    assert not any(str(tmp_path) in line for line in said)
