"""Files a tool attaches by a URL: fetched below an address the operator
allowed, and from nowhere else. A refusal names the addresses that are
allowed, never the URL given."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

import anyio
import httpx
import pytest

from benethos_mailbox_common.values import urls as addresses
from benethos_mailbox_mcp.attach import fetch, sources
from benethos_mailbox_mcp.errors import ToolError

NOTHING = "Nothing was saved or sent."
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
        addresses=(addresses.fetch_address(PREFIX),),
        transport=httpx.MockTransport(found),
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


async def test_a_length_larger_than_what_is_left_is_refused_unread() -> None:
    async def body() -> AsyncIterator[bytes]:
        raise AssertionError("the body was read")
        yield b""

    _, allowed = remote(
        httpx.Response(200, headers={"content-length": "500"}, content=body())
    )
    assert "500 bytes is more than the 100 bytes left" in await refused_url(allowed)


@pytest.mark.parametrize("length", ["many", "\u00b2".encode("latin-1"), b"-1"])
async def test_a_length_that_is_no_number_is_not_heeded(length: str | bytes) -> None:
    raw = length if isinstance(length, bytes) else length.encode()
    _, allowed = remote(
        httpx.Response(200, headers=[(b"content-length", raw)], content=b"x" * 500)
    )
    assert "500 bytes is more than the 100 bytes left" in await refused_url(allowed)


async def test_a_url_the_library_refuses_is_an_answer() -> None:
    _, allowed = remote(httpx.InvalidURL("a word of the library"))
    said = await refused_url(allowed)
    assert "it is no URL that can be asked" in said and "library" not in said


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
    monkeypatch.setattr(fetch, "FETCH_SECONDS", 0.05)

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
            addresses=(addresses.fetch_address(prefix),), transport=transport
        )
        await fetched(allowed, prefix + "abc")
    assert made == [False, True]


async def test_the_refusal_names_five_addresses_and_counts_the_rest() -> None:
    prefixes = tuple(
        addresses.fetch_address(f"https://files{n}.example.org/shared/")
        for n in range(6)
    )
    said = await refused_url(sources.Allowed(addresses=prefixes))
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
    assert str(addresses.fetch_address(written)) == shown
