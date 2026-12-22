"""How many files a server fetches to attach at once: a cap for every
caller together and one per caller. A fetch beyond either is refused at
once, and every fetch gives its place back, however it ends."""

from __future__ import annotations

import anyio
import httpx
import pytest

from benethos_mailbox_common.values import urls
from benethos_mailbox_mcp.attach import Fetches, fetch, sources
from benethos_mailbox_mcp.errors import ToolError

PREFIX = "https://files.example.org/shared/"
URL = f"{PREFIX}report.pdf"


class Held:
    """A host whose answers wait until ``free`` is set, and which counts
    the requests that reached it."""

    def __init__(self) -> None:
        self.free = anyio.Event()
        self.reached = 0
        self.arrived = anyio.Event()

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.reached += 1
        self.arrived.set()
        await self.free.wait()
        return httpx.Response(200, content=b"%PDF-1.7")


def _allowed(
    transport: httpx.AsyncBaseTransport, fetches: Fetches, caller: str | None
) -> sources.Allowed:
    return sources.Allowed(
        addresses=(urls.fetch_address(PREFIX),),
        transport=transport,
        fetches=fetches,
        caller=caller,
    )


async def _read(allowed: sources.Allowed) -> bytes:
    with sources.allowing(allowed):
        return await sources.read(URL, "report.pdf", 100)


async def _refused(allowed: sources.Allowed) -> str:
    with pytest.raises(ToolError) as caught:
        await _read(allowed)
    return str(caught.value)


async def test_one_caller_beyond_its_cap_is_refused_at_once() -> None:
    host = Held()
    transport = httpx.MockTransport(host)
    fetches = Fetches(at_once=8, per_caller=1)
    alice = _allowed(transport, fetches, "alice")
    bob = _allowed(transport, fetches, "bob")
    async with anyio.create_task_group() as tasks:
        tasks.start_soon(_read, alice)
        await host.arrived.wait()
        with anyio.fail_after(1):
            said = await _refused(alice)
        assert said == (
            "report.pdf: as many files as are fetched for you at once (1) are "
            "fetched now. Try again shortly. Nothing was saved or sent."
        )
        # Another caller still has its place.
        tasks.start_soon(_read, bob)
        host.free.set()
    assert host.reached == 2
    assert await _read(alice) == b"%PDF-1.7"


async def test_a_caller_keeps_its_other_places_when_one_ends() -> None:
    """The default of the programs per caller is two."""
    first, second = Held(), Held()
    hosts = iter([first, second, second, second])

    async def next_host(request: httpx.Request) -> httpx.Response:
        return await next(hosts)(request)

    alice = _allowed(
        httpx.MockTransport(next_host), Fetches(at_once=8, per_caller=2), "alice"
    )
    done: list[bytes] = []

    async def read() -> None:
        done.append(await _read(alice))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(read)
        await first.arrived.wait()
        tasks.start_soon(read)
        await second.arrived.wait()
        assert "for you at once (2)" in await _refused(alice)
        first.free.set()
        while not done:
            await anyio.sleep(0)
        second.arrived = anyio.Event()
        tasks.start_soon(read)
        await second.arrived.wait()
        assert "for you at once (2)" in await _refused(alice)
        second.free.set()
    assert len(done) == 3
    assert await _read(alice) == b"%PDF-1.7"


async def test_the_cap_of_the_server_holds_across_callers() -> None:
    host = Held()
    transport = httpx.MockTransport(host)
    fetches = Fetches(at_once=1, per_caller=2)
    async with anyio.create_task_group() as tasks:
        tasks.start_soon(_read, _allowed(transport, fetches, "alice"))
        await host.arrived.wait()
        with anyio.fail_after(1):
            said = await _refused(_allowed(transport, fetches, "bob"))
        assert said == (
            "report.pdf: as many files as this server fetches at once (1) are "
            "fetched now. Try again shortly. Nothing was saved or sent."
        )
        host.free.set()
    assert host.reached == 1


async def test_the_token_program_counts_without_a_caller() -> None:
    host = Held()
    fetches = Fetches(at_once=1)
    allowed = _allowed(httpx.MockTransport(host), fetches, None)
    async with anyio.create_task_group() as tasks:
        tasks.start_soon(_read, allowed)
        await host.arrived.wait()
        assert "this server fetches at once (1)" in await _refused(allowed)
        host.free.set()
    assert await _read(allowed) == b"%PDF-1.7"


async def test_a_failed_fetch_gives_its_place_back() -> None:
    fetches = Fetches(at_once=1, per_caller=1)
    failing = httpx.MockTransport(lambda _: httpx.Response(503))
    assert "answered 503" in await _refused(_allowed(failing, fetches, "alice"))
    gone = httpx.MockTransport(_unreachable)
    assert "could not be reached" in await _refused(_allowed(gone, fetches, "alice"))
    working = httpx.MockTransport(lambda _: httpx.Response(200, content=b"%PDF"))
    assert await _read(_allowed(working, fetches, "alice")) == b"%PDF"


def _unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


async def test_a_fetch_that_runs_out_of_time_gives_its_place_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fetch, "FETCH_SECONDS", 0.05)
    fetches = Fetches(at_once=1, per_caller=1)
    host = Held()
    slow = _allowed(httpx.MockTransport(host), fetches, "alice")
    with anyio.fail_after(2):
        assert "did not answer in time" in await _refused(slow)
    host.free.set()
    assert await _read(slow) == b"%PDF-1.7"


async def test_a_url_outside_the_addresses_takes_no_place() -> None:
    host = Held()
    fetches = Fetches(at_once=1, per_caller=1)
    allowed = _allowed(httpx.MockTransport(host), fetches, "alice")
    with sources.allowing(allowed), pytest.raises(ToolError):
        await sources.read("https://other.example.org/x.pdf", "x.pdf", 100)
    host.free.set()
    assert await _read(allowed) == b"%PDF-1.7"
