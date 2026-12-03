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
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import anyio
import httpx
import pytest

from benethos_mailbox_mcp import config, sources
from benethos_mailbox_mcp.errors import ToolError

NOTHING = "Nothing was saved or sent."


@pytest.fixture
def folder(tmp_path: Path) -> Iterator[Path]:
    """The folder files are read from, allowed for the test."""
    found = (tmp_path / "outgoing").resolve()
    found.mkdir()
    with sources.allowing(sources.Allowed(folders=(found,))):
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
                    config.address("https://files.example.org/shared/"),
                    config.address("https://files.example.org/other/"),
                    config.address("http://127.0.0.1:8080/v1/links/"),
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


# --- a URL ----------------------------------------------------------------

PREFIX = "https://files.example.org/shared/"
URL = PREFIX + "report.pdf?key=abc"


class Remote:
    """The other server: answers each request with ``answer``, and records
    what it was asked."""

    def __init__(self, answer: httpx.Response | Exception) -> None:
        self.answer = answer
        self.asked: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def remote(answer: httpx.Response | Exception) -> tuple[Remote, sources.Allowed]:
    """The other server, and the addresses that allow it."""
    found = Remote(answer)
    allowed = sources.Allowed(
        addresses=(config.address(PREFIX),), transport=httpx.MockTransport(found)
    )
    return found, allowed


async def fetched(allowed: sources.Allowed, url: str = URL, left: int = 100) -> bytes:
    with sources.allowing(allowed):
        return await sources.read(url, "report.pdf", left)


async def refused_url(allowed: sources.Allowed, url: str = URL, left: int = 100) -> str:
    """What the model reads when ``url`` is refused: never the URL, which
    may carry a secret."""
    with sources.allowing(allowed), pytest.raises(ToolError) as caught:
        await sources.read(url, "report.pdf", left)
    said = str(caught.value)
    assert said.startswith("report.pdf: ") and said.endswith(NOTHING), said
    assert url not in said and "key=abc" not in said and "report.pdf?" not in said
    return said


async def test_a_url_under_an_address_is_fetched_as_it_is(
    caplog: pytest.LogCaptureFixture,
) -> None:
    other, allowed = remote(httpx.Response(200, content=b"%PDF-1.7"))
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        assert await fetched(allowed) == b"%PDF-1.7"
    [request] = other.asked
    assert str(request.url) == URL
    assert request.headers["accept-encoding"] == "identity"
    assert "authorization" not in request.headers
    [line] = [r.getMessage() for r in caplog.records]
    assert line.startswith(
        "fetched a file to attach over https from files.example.org: 8 bytes in "
    )
    assert "report" not in line and "shared" not in line


async def test_without_addresses_no_url_is_fetched() -> None:
    said = await refused_url(sources.Allowed())
    assert "MAILBOX_MCP_ATTACH_URLS is not set" in said


@pytest.mark.parametrize(
    "url",
    [
        "https://files.example.org.elsewhere.example/shared/report.pdf",
        "https://files.example.org:8443/shared/report.pdf",
        "http://files.example.org/shared/report.pdf",
        "https://files.example.org/other/report.pdf",
        "https://files.example.org/shared-not/report.pdf",
        "https://files.example.org/shared/../other/report.pdf",
        "https://files.example.org/shared/%2e%2e/other/report.pdf",
        "https://user@files.example.org/shared/report.pdf",
        "ftp://files.example.org/shared/report.pdf",
        "https://files.example.org/shared/report.pdf#part",
    ],
)
async def test_a_url_under_no_address_asks_nothing(
    url: str, caplog: pytest.LogCaptureFixture
) -> None:
    other, allowed = remote(httpx.Response(200, content=b"x"))
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        said = await refused_url(allowed, url)
    assert said == (
        "report.pdf: the URL lies under none of the addresses this server fetches"
        " from: https://files.example.org:443/shared/. Another one goes into"
        f" MAILBOX_MCP_ATTACH_URLS. Nothing was requested. {NOTHING}"
    )
    assert other.asked == []
    [line] = [r.getMessage() for r in caplog.records]
    assert "example" not in line


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (302, "files.example.org answered 302. No redirect is followed."),
        (404, "files.example.org answered 404. A link that ran out answers so."),
        (503, "files.example.org answered 503. Try again later."),
    ],
)
async def test_an_answer_other_than_200(status: int, said: str) -> None:
    answer = httpx.Response(
        status,
        headers={"location": "https://elsewhere.example/x"},
        content=b"the body of an error",
    )
    other, allowed = remote(answer)
    found = await refused_url(allowed)
    assert said in found and "the body" not in found
    assert len(other.asked) == 1


async def test_a_compressed_answer_is_refused_unread() -> None:
    _, allowed = remote(
        httpx.Response(200, headers={"content-encoding": "gzip"}, content=b"x")
    )
    assert "came compressed" in await refused_url(allowed)


async def test_a_length_larger_than_what_is_left() -> None:
    _, allowed = remote(
        httpx.Response(200, headers={"content-length": "500"}, content=b"x" * 500)
    )
    assert "500 bytes is more than the 100 bytes left" in await refused_url(allowed)


async def test_a_body_without_a_length_is_cut_where_it_passes_what_is_left() -> None:
    async def body() -> AsyncIterator[bytes]:
        for _ in range(10):
            yield b"x" * 30

    _, allowed = remote(httpx.Response(200, content=body()))
    assert "120 bytes is more than the 100 bytes left" in await refused_url(allowed)


async def test_an_empty_answer() -> None:
    _, allowed = remote(httpx.Response(200, content=b""))
    assert "the file is empty" in await refused_url(allowed)


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), TimeoutError()],
)
async def test_a_host_that_cannot_be_reached(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    _, allowed = remote(error)
    with caplog.at_level(logging.INFO, "benethos_mailbox_mcp"):
        said = await refused_url(allowed)
    assert "files.example.org could not be reached or did not answer in time" in said
    assert "refused" not in said and "slow" not in said
    [line] = [r.getMessage() for r in caplog.records]
    assert line == (
        "a file to attach was not fetched over https from files.example.org: "
        "the host could not be reached"
    )


async def test_one_fetch_ends_after_its_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sources, "FETCH_SECONDS", 0.05)

    async def slow() -> AsyncIterator[bytes]:
        yield b"x"
        await anyio.sleep(1)
        yield b"y"

    _, allowed = remote(httpx.Response(200, content=slow()))
    assert "did not answer in time" in await refused_url(allowed)


async def test_this_machine_is_asked_without_the_proxy_of_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """httpx would hand a link to this machine to the proxy."""
    made: list[bool] = []
    real = httpx.AsyncClient

    def client(**options: object) -> httpx.AsyncClient:
        made.append(bool(options["trust_env"]))
        return real(**options)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncClient", client)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=b"x"))
    for prefix in ("http://127.0.0.1:8080/v1/links/", PREFIX):
        allowed = sources.Allowed(
            addresses=(config.address(prefix),), transport=transport
        )
        await fetched(allowed, prefix + "abc")
    assert made == [False, True]


async def test_the_refusal_names_five_addresses_and_counts_the_rest() -> None:
    addresses = tuple(
        config.address(f"https://files{n}.example.org/shared/") for n in range(6)
    )
    said = await refused_url(sources.Allowed(addresses=addresses))
    shown = ", ".join(f"https://files{n}.example.org:443/shared/" for n in range(5))
    assert f"fetches from: {shown} and 1 more." in said
    assert "files5" not in said


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("http://127.0.0.1", "http://127.0.0.1:80/"),
        ("http://127.0.0.1:8080/v1/links", "http://127.0.0.1:8080/v1/links/"),
        ("http://[::1]:8080/a/", "http://[::1]:8080/a/"),
        ("https://Files.example.org/a%2Cb/", "https://files.example.org:443/a%2Cb/"),
    ],
)
def test_an_address_is_shown_with_its_port(written: str, shown: str) -> None:
    """As it is compared: the port written out, the host in small
    letters, a comma in the path as %2C."""
    assert str(config.address(written)) == shown
