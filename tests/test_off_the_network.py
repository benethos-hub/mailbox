"""The guard of ``conftest.py`` at the root: what a test asks for beyond
this machine is refused before it is sent, by whichever way it goes, and
the loops of the tests keep no port."""

from __future__ import annotations

import asyncio
import contextlib
import socket
import struct
import sys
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
        _asks_a_server,
    ],
)
def test_nothing_leaves_this_machine(
    way: Any, asked_beyond_this_machine: list[str]
) -> None:
    with pytest.raises(AssertionError, match="it must stay offline"):
        way()

    assert _refused(asked_beyond_this_machine)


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
