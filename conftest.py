"""The whole suite stays on this machine.

Every test of the packages and of ``tests/`` runs offline: a mail server,
a provider and an upstream are fakes. This holds it to that. A lookup of
a name and a connection to an address that is not this machine's are
refused before anything is sent, and the test that asked fails, also
where the code under test takes the refusal for a host that is away.

What runs on this machine passes: a server a test starts, the test
database, the browsers. A process a test starts is not held to it.

On Windows it also frees the ports the loops of the tests use, see
``_closed_at_once``.
"""

from __future__ import annotations

import asyncio
import ipaddress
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
# What was asked for in vain since the last test ended.
ASKED: list[str] = []


class OffThisMachineError(AssertionError):
    """No error of the network, so that no code takes it for one."""


def _name(host: object) -> str:
    """The host as text: a library may hand it on as bytes."""
    if isinstance(host, bytes):
        return host.decode("ascii", "replace")
    return "" if host is None else str(host)


def _here(host: object) -> bool:
    """Whether ``host`` is this machine: none, localhost, or an address of
    the loopback, also one to listen on that names every interface."""
    name = _name(host)
    if name in ("", "localhost", socket.gethostname()):
        return True
    try:
        address = ipaddress.ip_address(name.partition("%")[0])
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def _numeric(host: object) -> bool:
    """Whether ``host`` is an address already: it is looked up nowhere."""
    try:
        ipaddress.ip_address(_name(host).partition("%")[0])
    except ValueError:
        return False
    return True


def _refuse(what: str) -> None:
    ASKED.append(what)
    raise OffThisMachineError(f"a test asked for {what}: it must stay offline")


def _lookup(real: Callable[..., Any]) -> Callable[..., Any]:
    def looked_up(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not _here(host) and not _numeric(host):
            _refuse(f"the address of {_name(host)}")
        return real(host, *args, **kwargs)

    return looked_up


def _connection(real: Callable[..., Any]) -> Callable[..., Any]:
    """A call of a socket that names an address, a pair of a host and a
    port among its arguments: ``connect``, and ``sendto``, by which a name
    server is asked. The same of the proactor asyncio uses on Windows."""

    def connected(*args: Any, **kwargs: Any) -> Any:
        for value in (*args, *kwargs.values()):
            if not isinstance(value, tuple) or len(value) < 2:
                continue
            if value[1] == NAMES or not _here(value[0]):
                _refuse(f"a connection to {_name(value[0])} port {value[1]}")
        return real(*args, **kwargs)

    return connected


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


def pytest_configure() -> None:
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex"):
        setattr(socket, name, _lookup(getattr(socket, name)))
    for name in ("gethostbyaddr", "getnameinfo"):
        setattr(socket, name, _reverse(getattr(socket, name)))
    for name in ("connect", "connect_ex", "sendto"):
        setattr(socket.socket, name, _connection(getattr(socket.socket, name)))
    if sys.platform == "win32":
        for loop in (BaseProactorEventLoop, BaseSelectorEventLoop):
            made: Any = loop
            made._make_self_pipe = _closed_at_once(made._make_self_pipe)
        for name in ("connect", "sendto"):
            real = getattr(asyncio.IocpProactor, name)
            setattr(asyncio.IocpProactor, name, _connection(real))


@pytest.fixture(autouse=True)
def asked_beyond_this_machine() -> Iterator[list[str]]:
    """What the test asked for in vain. Fails it at its end, whatever became
    of the refusal, unless the test took the list and cleared it."""
    ASKED.clear()
    yield ASKED
    asked = list(dict.fromkeys(ASKED))
    ASKED.clear()
    if asked:
        pytest.fail(f"the test left this machine for {', '.join(asked)}")
