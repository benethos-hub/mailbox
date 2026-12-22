"""The guard of ``conftest.py`` at the root: what a test asks for beyond
this machine is refused before it is sent, by whichever way it goes, and
the loops of the tests keep no port."""

from __future__ import annotations

import asyncio
import contextlib
import gc
import os
import socket
import struct
import sys
import urllib.request
import warnings
from typing import Any

import dns.asyncresolver
import httpx
import pytest

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.discovery.dns import mx_hosts
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.domain.rights import ADMIN_SERVICE
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import ProviderUnavailableError

from .repository_helpers import ROOT

pytest_plugins = ["pytester"]

# An address reserved for documents (RFC 5737), which reaches nobody.
ELSEWHERE = ("192.0.2.1", 443)
CALLER = Access("usr_guard", "guard", [], service=ADMIN_SERVICE)


def _refused(asked: list[str]) -> list[str]:
    """What was asked for, taken off the list, so this test passes."""
    found = list(asked)
    asked.clear()
    return found


def _connects() -> None:
    with socket.socket() as sock:
        sock.connect(ELSEWHERE)


def _sends_a_datagram() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(b"x", ELSEWHERE)


def _connects_as_asyncio_does() -> None:
    async def connect() -> None:
        await asyncio.open_connection(*ELSEWHERE)

    asyncio.run(connect())


def _sends_as_asyncio_does() -> None:
    async def send() -> None:
        loop = asyncio.get_running_loop()
        await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, remote_addr=ELSEWHERE
        )

    asyncio.run(send())


def _looks_a_name_up() -> None:
    socket.getaddrinfo("mail.example.org", 443)


def _asks_whose_address_it_is() -> None:
    socket.gethostbyaddr(ELSEWHERE[0])


def _asks_the_name_of_an_address() -> None:
    socket.getnameinfo(ELSEWHERE, 0)


def _connects_by_its_code() -> None:
    with socket.socket() as sock:
        sock.connect_ex(ELSEWHERE)


def _connects_over_ipv6() -> None:
    with socket.socket(socket.AF_INET6) as sock:
        sock.connect(("2001:db8::1", 9))


def _connects_to_a_mapped_address() -> None:
    with socket.socket(socket.AF_INET6) as sock:
        sock.connect(("::ffff:192.0.2.1", 9, 0, 0))


def _looks_a_name_up_as_c_does() -> None:
    socket.gethostbyname_ex("mail.example.org")


def _looks_up_what_reads_like_an_address() -> None:
    socket.getaddrinfo("192.0.2.1%x", 80)


def _connects_on_a_loop_of_selectors() -> None:
    async def connect() -> None:
        await asyncio.open_connection(*ELSEWHERE)

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(connect())


def _asks_a_server() -> None:
    httpx.get("https://mail.example.org/")


@pytest.mark.parametrize(
    "way",
    [
        _connects,
        _sends_a_datagram,
        _connects_as_asyncio_does,
        _sends_as_asyncio_does,
        _looks_a_name_up,
        _asks_whose_address_it_is,
        _asks_the_name_of_an_address,
        _connects_by_its_code,
        _connects_over_ipv6,
        _connects_to_a_mapped_address,
        _looks_a_name_up_as_c_does,
        _looks_up_what_reads_like_an_address,
        _connects_on_a_loop_of_selectors,
        _asks_a_server,
    ],
)
def test_nothing_leaves_this_machine(
    way: Any, asked_beyond_this_machine: list[str]
) -> None:
    with pytest.raises(AssertionError, match="it must stay offline"):
        way()

    assert _refused(asked_beyond_this_machine)


def test_a_datagram_asyncio_sends_later_is_refused(
    asked_beyond_this_machine: list[str],
) -> None:
    """asyncio keeps the refusal to itself, so the list alone tells."""

    async def send() -> None:
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, local_addr=("127.0.0.1", 0)
        )
        with contextlib.suppress(AssertionError):
            transport.sendto(b"x", ELSEWHERE)
        await asyncio.sleep(0)
        transport.close()

    asyncio.run(send())
    assert _refused(asked_beyond_this_machine)


@pytest.mark.skipif(not hasattr(socket.socket, "sendmsg"), reason="not on Windows")
def test_a_message_of_several_parts_is_refused(
    asked_beyond_this_machine: list[str],
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        with pytest.raises(AssertionError, match="it must stay offline"):
            sock.sendmsg([b"x"], [], 0, ELSEWHERE)
    assert _refused(asked_beyond_this_machine)


def test_a_refused_connection_leaves_no_socket_open(
    asked_beyond_this_machine: list[str],
) -> None:
    """The one who opened it closes it for an error of the network alone."""
    gc.collect()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(AssertionError):
            socket.create_connection(ELSEWHERE)
        gc.collect()
    assert _refused(asked_beyond_this_machine)
    assert not [str(w.message) for w in caught if "unclosed" in str(w.message)]


def test_no_proxy_is_named() -> None:
    names = {name.upper() for name in os.environ}
    assert not names & {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY"}
    assert os.environ["NO_PROXY"] == "*"
    assert urllib.request.getproxies().keys() <= {"no"}


def test_a_proxy_on_this_machine_carries_nothing_out(
    monkeypatch: pytest.MonkeyPatch, asked_beyond_this_machine: list[str]
) -> None:
    """A connection to it stays here, and the request does not."""
    with socket.create_server(("127.0.0.1", 0)) as proxy:
        proxy.settimeout(0.2)
        address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
        for name in ("HTTPS_PROXY", "HTTP_PROXY"):
            monkeypatch.setenv(name, address)
        with pytest.raises(AssertionError, match="it must stay offline"):
            httpx.get("https://mail.example.org/", timeout=2)
        with pytest.raises(TimeoutError):
            proxy.accept()
    assert _refused(asked_beyond_this_machine)


INNER = """
import socket

import pytest


def ask():
    try:
        socket.getaddrinfo("mail.example.org", 25)
    except AssertionError:
        pass


def test_that_swallows_the_refusal():
    ask()


def test_that_asks_for_nothing():
    pass


@pytest.fixture(scope="module")
def client():
    ask()
    yield
    ask()


def test_whose_fixture_swallows_it(client):
    pass
"""


def test_whoever_swallows_a_refusal_fails(pytester: pytest.Pytester) -> None:
    """In a run of its own, with the guard as it is: at the end of a test,
    in a fixture of its module, and after the last test."""
    pytester.makeconftest((ROOT / "conftest.py").read_text(encoding="utf-8"))
    pytester.makepyfile(INNER)

    ran = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:xdist")

    ran.assert_outcomes(passed=2, errors=3)
    said = ran.stdout.str()
    assert "Failed: the test left this machine for the address of mail" in said
    assert "Failed: a fixture, or what an earlier test left running, left" in said
    assert "Failed: something after the last test left this machine" in said


def test_this_machine_is_reached(asked_beyond_this_machine: list[str]) -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        socket.create_connection(("localhost", port), timeout=5).close()

    assert asked_beyond_this_machine == []


def test_an_address_in_numbers_is_asked_of_nobody(
    asked_beyond_this_machine: list[str],
) -> None:
    flags = socket.NI_NUMERICHOST | socket.NI_NUMERICSERV

    assert socket.getnameinfo(ELSEWHERE, flags) == ("192.0.2.1", "443")
    assert asked_beyond_this_machine == []


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere a pair has no port")
def test_a_loop_keeps_no_port_after_it() -> None:
    """Closed without a wait, so Windows keeps neither end. The loop is
    woken over them as ever."""

    async def woken() -> list[tuple[int, ...]]:
        loop: Any = asyncio.get_running_loop()
        await asyncio.to_thread(lambda: None)
        kept = [
            sock.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 4)
            for sock in (loop._ssock, loop._csock)
        ]
        return [struct.unpack("hh", one) for one in kept]

    assert asyncio.run(woken()) == [(1, 0), (1, 0)]


def test_a_pair_of_a_test_keeps_what_was_written_before_it_closed() -> None:
    one, other = socket.socketpair()
    with other:
        one.sendall(b"x" * 5000)
        one.close()
        read = b"".join(iter(lambda: other.recv(4096), b""))

    assert len(read) == 5000


def test_a_sign_in_with_a_code_asks_no_provider(
    asked_beyond_this_machine: list[str],
) -> None:
    """The services as built by default, with the project's own app: a test
    that starts a sign-in without a fake would get a real code."""
    services = build_services(Settings(storage="memory", sync_interval=0))

    with contextlib.suppress(Exception):
        asyncio.run(services.oauth.start_device(CALLER, ProviderType.MICROSOFT))

    assert _refused(asked_beyond_this_machine) == [
        "the address of login.microsoftonline.com"
    ]


def test_autodiscovery_asks_no_host(asked_beyond_this_machine: list[str]) -> None:
    services = build_services(Settings(storage="memory", sync_interval=0))

    with contextlib.suppress(Exception):
        asyncio.run(services.discovery.discover(CALLER, "someone@example.org"))

    assert "the address of autoconfig.example.org" in _refused(
        asked_beyond_this_machine
    )


@pytest.mark.parametrize("server", ["192.0.2.1", "127.0.0.1"])
def test_autodiscovery_asks_no_name_server(
    asked_beyond_this_machine: list[str], server: str
) -> None:
    """Also none on this machine, which would hand the question on. The
    library of the lookup takes the refusal for a server that is away and
    tries on, so the test fails by the list alone."""
    resolver = dns.asyncresolver.Resolver(configure=False)
    resolver.nameservers = [server]

    with pytest.raises(ProviderUnavailableError):
        asyncio.run(mx_hosts("example.org", resolver, timeout=0.5))

    assert set(_refused(asked_beyond_this_machine)) == {
        f"a connection to {server} port 53"
    }
