"""The whole suite stays on this machine.

Every test of the packages and of ``tests/`` runs offline: a mail server,
a provider and an upstream are fakes. This holds it to that. A lookup of
a name and a connection to an address that is not this machine's are
refused before anything is sent, and the test that asked fails, also
where the code under test takes the refusal for a host that is away.

What runs on this machine passes: a server a test starts, the test
database, the browsers. A proxy of this machine would carry a request
out, so the environment names none while the suite runs.

It holds what goes through the module ``socket`` of Python. The browsers
of the service's tests have a guard of their own
(``tests/browser/off_the_network.py``). Not held to it are any other
process a test starts, a library in C that is given an address
in numbers, such as libpq, and the lookup of this machine's own name,
which a name server may be asked for.

On Windows it also frees the ports the loops of the tests use, see
``_closed_at_once``.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import socket
import struct
import sys
from asyncio.proactor_events import BaseProactorEventLoop
from asyncio.selector_events import BaseSelectorEventLoop
from collections.abc import Callable, Iterator
from typing import Any

import pytest

# The port of a name server. One on this machine hands the question on, as
# most Linux systems have it, so it is refused there as well.
NAMES = 53
# What was asked for in vain and no test was failed for yet.
ASKED: list[str] = []
# What names a proxy to a library, in either case. NO_PROXY for every host
# keeps the proxy of the system settings out as well, on Windows and macOS.
PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY")
NO_PROXY = "NO_PROXY"


class OffThisMachineError(AssertionError):
    """No error of the network, so that no code takes it for one."""


def _name(host: object) -> str:
    """The host as text: a library may hand it on as bytes."""
    if isinstance(host, bytes):
        return host.decode("ascii", "replace")
    return "" if host is None else str(host)


def _address(name: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """``name`` as an address, None for the name of a host. An address of
    IPv6 may name its interface behind a ``%``, one of IPv4 none."""
    before, _, _ = name.partition("%")
    try:
        return ipaddress.ip_address(before if ":" in before else name)
    except ValueError:
        return None


def _here(host: object) -> bool:
    """Whether ``host`` is this machine: none, localhost, or an address of
    the loopback, also one to listen on that names every interface."""
    name = _name(host)
    if name in ("", "localhost", socket.gethostname()):
        return True
    address = _address(name)
    return address is not None and (address.is_loopback or address.is_unspecified)


def _numeric(host: object) -> bool:
    """Whether ``host`` is an address already: it is looked up nowhere."""
    return _address(_name(host)) is not None


def _refuse(what: str) -> None:
    ASKED.append(what)
    raise OffThisMachineError(f"a test asked for {what}: it must stay offline")


def _lookup(real: Callable[..., Any]) -> Callable[..., Any]:
    def looked_up(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not _here(host) and not _numeric(host):
            _refuse(f"the address of {_name(host)}")
        return real(host, *args, **kwargs)

    return looked_up


def _elsewhere(value: object) -> bool:
    """Whether ``value`` is a pair of a host and a port beyond this
    machine, or a name server on it."""
    if not isinstance(value, tuple) or len(value) < 2:
        return False
    return value[1] == NAMES or not _here(value[0])


def _connection(real: Callable[..., Any]) -> Callable[..., Any]:
    """A call of a socket that names an address among its arguments:
    ``connect``, and ``sendto``, by which a name server is asked. The same
    of the proactor asyncio uses on Windows. A socket that was to connect
    is closed first: whoever made it does so for an error of the network
    alone, and one left open is reported in a later test."""

    def connected(*args: Any, **kwargs: Any) -> Any:
        for value in filter(_elsewhere, (*args, *kwargs.values())):
            if real.__name__.startswith("connect") and isinstance(
                args[0], socket.socket
            ):
                args[0].close()
            _refuse(f"a connection to {_name(value[0])} port {value[1]}")
        return real(*args, **kwargs)

    return connected


def _message(real: Callable[..., Any]) -> Callable[..., Any]:
    """``sendmsg``, whose address is the last of its arguments, behind
    others that may be tuples as well."""

    def sent(sock: Any, buffers: Any, *rest: Any) -> Any:
        if len(rest) > 2 and _elsewhere(rest[2]):
            _refuse(f"a connection to {_name(rest[2][0])} port {rest[2][1]}")
        return real(sock, buffers, *rest)

    return sent


def _reverse(real: Callable[..., Any]) -> Callable[..., Any]:
    """A lookup of the name of an address, given as a text or as a pair of
    a host and a port. Told to answer in numbers it asks nobody."""

    def named(address: Any, flags: int = 0) -> Any:
        host = address[0] if isinstance(address, tuple) else address
        if not flags & socket.NI_NUMERICHOST and not _here(host):
            _refuse(f"the name of {_name(host)}")
        return real(address, flags) if isinstance(address, tuple) else real(address)

    return named


def _closed_at_once(real: Callable[..., None]) -> Callable[..., None]:
    """The channel asyncio wakes a loop by, whose two ends free their ports
    as they close. A pair of sockets of a test keeps what was written into
    it: closed so, what is not read yet would be lost.

    On Windows asyncio wakes each loop over a TCP connection to itself, and
    Windows keeps the port of a closed one for minutes (TIME_WAIT). The
    suite opens thousands of loops, so it used up nearly every port, and a
    new pair that met the two ports of a kept one waited for ever
    (2026-12-22)."""

    def made(loop: Any) -> None:
        real(loop)
        for sock in (loop._ssock, loop._csock):
            sock.setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0)
            )

    return made


def _no_proxy() -> None:
    for name in PROXIES:
        for spelt in (name, name.lower()):
            os.environ.pop(spelt, None)
    for spelt in (NO_PROXY, NO_PROXY.lower()):
        os.environ[spelt] = "*"


def pytest_configure() -> None:
    _no_proxy()
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex"):
        setattr(socket, name, _lookup(getattr(socket, name)))
    for name in ("gethostbyaddr", "getnameinfo"):
        setattr(socket, name, _reverse(getattr(socket, name)))
    for name in ("connect", "connect_ex", "sendto"):
        setattr(socket.socket, name, _connection(getattr(socket.socket, name)))
    # Not on Windows.
    if hasattr(socket.socket, "sendmsg"):
        socket.socket.sendmsg = _message(socket.socket.sendmsg)
    if sys.platform == "win32":
        for loop in (BaseProactorEventLoop, BaseSelectorEventLoop):
            made: Any = loop
            made._make_self_pipe = _closed_at_once(made._make_self_pipe)
        for name in ("connect", "sendto"):
            real = getattr(asyncio.IocpProactor, name)
            setattr(asyncio.IocpProactor, name, _connection(real))


def _fail_for_what_was_asked(who: str) -> None:
    asked = list(dict.fromkeys(ASKED))
    ASKED.clear()
    if asked:
        pytest.fail(f"{who} left this machine for {', '.join(asked)}")


@pytest.fixture(autouse=True, scope="session")
def asked_after_the_last_test() -> Iterator[None]:
    """What a fixture of a module or of the session asked for as it ended,
    after the last test."""
    yield
    _fail_for_what_was_asked("something after the last test")


@pytest.fixture(autouse=True)
def asked_beyond_this_machine() -> Iterator[list[str]]:
    """What the test asked for in vain. Fails it at its end, whatever became
    of the refusal, unless the test took the list and cleared it. What was
    asked between two tests fails the next one before it begins: a fixture
    of its module, or what an earlier test left running."""
    _fail_for_what_was_asked("a fixture, or what an earlier test left running,")
    yield ASKED
    _fail_for_what_was_asked("the test")
