"""Files a tool attaches by ``source``: read from the folders the
operator allowed, or fetched below an address it allowed, and nothing
else. A refusal names what is allowed, never the path or the URL
given, and no log line names a folder."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from benethos_mailbox_common.values import urls as addresses
from benethos_mailbox_mcp.attach import refusals, sources
from benethos_mailbox_mcp.errors import ToolError

NOTHING = "Nothing was saved or sent."


async def refused(source: str, left: int = refusals.MAX_BYTES) -> str:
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
    assert there == (
        "report.pdf: the path lies outside the folders this server attaches"
        f" from: {folder}. Another one goes into MAILBOX_MCP_ATTACH_DIRS. {NOTHING}"
    )
    assert "secret" not in there and "missing" not in there


@pytest.fixture
def two(tmp_path: Path) -> Iterator[tuple[Path, Path]]:
    """Two folders allowed, in this order."""
    first, second = (tmp_path / "first").resolve(), (tmp_path / "second").resolve()
    for each in (first, second):
        each.mkdir()
    with sources.allowing(sources.Allowed(folders=(first, second))):
        yield first, second


async def test_the_same_name_in_two_folders_is_the_first(
    two: tuple[Path, Path],
) -> None:
    first, second = two
    (first / "report.pdf").write_bytes(b"first")
    (second / "report.pdf").write_bytes(b"second")
    assert await sources.read("report.pdf", "report.pdf", 100) == b"first"


async def test_a_name_in_the_second_folder_alone_is_found(
    two: tuple[Path, Path],
) -> None:
    first, second = two
    (first / "report.pdf").mkdir()
    (second / "report.pdf").write_bytes(b"second")
    assert await sources.read("report.pdf", "report.pdf", 100) == b"second"


async def test_an_absolute_path_in_the_second_folder(two: tuple[Path, Path]) -> None:
    _, second = two
    (second / "report.pdf").write_bytes(b"second")
    found = await sources.read(str(second / "report.pdf"), "report.pdf", 100)
    assert found == b"second"


async def test_up_from_the_first_folder_into_the_second_is_outside(
    two: tuple[Path, Path],
) -> None:
    """Each folder bounds the relative path looked for in it."""
    _, second = two
    (second / "report.pdf").write_bytes(b"second")
    assert "outside the folders" in await refused("../second/report.pdf")


async def test_a_name_in_no_folder_names_the_folders(
    two: tuple[Path, Path],
) -> None:
    first, second = two
    assert await refused("missing.pdf") == (
        "report.pdf: there is no file of that name in the folders this server"
        f" attaches from: {first}, {second}. Another one goes into"
        f" MAILBOX_MCP_ATTACH_DIRS. {NOTHING}"
    )


async def test_the_refusal_names_five_folders_and_counts_the_rest(
    tmp_path: Path,
) -> None:
    folders = tuple((tmp_path / f"f{n}").resolve() for n in range(7))
    for each in folders:
        each.mkdir()
    with sources.allowing(sources.Allowed(folders=folders)):
        said = await refused("missing.pdf")
    shown = ", ".join(str(each) for each in folders[:5])
    assert f"attaches from: {shown} and 2 more." in said
    assert str(folders[5]) not in said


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


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no pipe in the file system")
async def test_a_pipe_is_no_file_and_holds_nothing_up(folder: Path) -> None:
    pipe = folder / "report.pdf"
    os.mkfifo(pipe)
    # Should the read wait for a writer, one comes after five seconds.
    writer = threading.Timer(5, lambda: os.close(os.open(pipe, os.O_WRONLY)))
    writer.start()
    began = time.monotonic()
    try:
        assert "no file of that name" in await refused("report.pdf")
    finally:
        writer.cancel()
    assert time.monotonic() - began < 4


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


async def test_a_name_no_system_takes_is_an_answer(folder: Path) -> None:
    assert "the system refused to read it" in await refused("a\0b")


async def test_a_name_the_system_may_not_look_at_is_an_answer(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As ``Path.is_file`` of Python before 3.14 passes it on."""

    def denied(self: Path) -> bool:
        raise PermissionError(13, "denied")

    monkeypatch.setattr(Path, "is_file", denied)
    assert "the system refused to read it" in await refused("report.pdf")


async def test_without_the_folder_setting_no_path_is_read(tmp_path: Path) -> None:
    (tmp_path / "report.pdf").write_bytes(b"x")
    said = await refused(str(tmp_path / "report.pdf"))
    assert "MAILBOX_MCP_ATTACH_DIRS is not set" in said
    assert "as data" in said


async def test_the_log_names_the_bytes_alone(
    folder: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (folder / "report.pdf").write_bytes(b"%PDF-1.7")
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        await sources.read("report.pdf", "report.pdf", 100)
    [line] = [r.getMessage() for r in caplog.records]
    assert line == "attached a file read from disk: 8 bytes"


def test_the_start_names_whether_a_folder_is_set_and_the_hosts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        sources.started(sources.Allowed())
        sources.started(
            sources.Allowed(
                folders=(tmp_path,),
                addresses=(
                    addresses.fetch_address("https://files.example.org/shared/"),
                    addresses.fetch_address("https://files.example.org/other/"),
                    addresses.fetch_address("http://127.0.0.1:8080/v1/links/"),
                ),
            )
        )
    said = [r.getMessage() for r in caplog.records]
    hosts = "http://127.0.0.1:8080, https://files.example.org:443"
    assert said == [
        "files to attach: no path is read",
        "files to attach: no URL is fetched",
        "files to attach: read from 1 folder(s) of MAILBOX_MCP_ATTACH_DIRS",
        f"files to attach: fetched from {hosts}",
    ]
    assert not any(str(tmp_path) in line for line in said)
