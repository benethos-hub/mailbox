"""Addresses a file may be fetched from, taken apart: those an MCP
server or the service allows, and a URL given to fetch, held to them
part by part. The service checks an address by the rules the MCP
server compares by."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

from .text import has_control

# The hosts an address may name over plain http: this machine.
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True, slots=True)
class FetchAddress:
    """A URL taken apart: an allowed address, or a URL given to fetch,
    held to those. The host in small letters, the
    port also where the URL leaves it out, the path decoded once and cut
    into its segments."""

    scheme: str
    host: str
    port: int
    path: tuple[str, ...]

    def covers(self, other: FetchAddress) -> bool:
        """Whether ``other`` lies under this address, compared part by
        part and the path segment by segment, never as text."""
        return (self.scheme, self.host, self.port) == (
            other.scheme,
            other.host,
            other.port,
        ) and other.path[: len(self.path)] == self.path

    def __str__(self) -> str:
        """The address with its port written out, as it is compared:
        ``http://127.0.0.1:80/v1/links/``."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        path = "".join(f"/{quote(part, safe='')}" for part in self.path)
        return f"{self.scheme}://{host}:{self.port}{path}/"


def fetch_address(value: str, *, query: bool = False) -> FetchAddress:
    """``value`` taken apart, else ValueError with the rule it breaks, never
    the value. http or https, a host, no user name and no fragment, a query
    only where ``query`` allows it. The path holds no backslash, no ``.``
    or ``..`` segment, also with a parameter after a ``;``, no empty one
    but at its end, no ``%`` once decoded and no byte that is no UTF-8."""
    if has_control(value) or any(char.isspace() for char in value):
        raise ValueError("an address holds no blank or control character")
    try:
        found = urlsplit(value)
        port = found.port
    except ValueError:
        raise ValueError("not an address") from None
    scheme = found.scheme.lower()
    if scheme not in _PORTS or not found.hostname:
        raise ValueError("an address is http or https and names a host")
    if "@" in found.netloc:
        raise ValueError("an address names no user")
    if "#" in value:
        raise ValueError("an address has no fragment")
    if "?" in value and not query:
        raise ValueError("an address has no query")
    if port == 0:
        raise ValueError("an address names no port 0")
    return FetchAddress(
        scheme, found.hostname, port or _PORTS[scheme], _segments(found.path)
    )


def as_compared(address: str, ascii_host: Callable[[str], str | None]) -> str:
    """``address`` as two addresses of one resource compare: scheme and
    host in lower case, the host in ASCII as ``ascii_host`` writes it,
    without the scheme's default port and a slash at the end, path and
    query as written. Unchanged when it cannot be taken apart, or names a
    user, a password or a fragment, which no resource does. The service
    compares by it the address an app asks a token for, the MCP server the
    address the token was made for."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return address
    if parts.hostname is None or "@" in parts.netloc or "#" in address:
        return address
    host = ascii_host(parts.hostname) or parts.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    scheme = parts.scheme.lower()
    shown = "" if port is None or port == _PORTS.get(scheme) else f":{port}"
    query = f"?{parts.query}" if parts.query else ""
    return f"{scheme}://{host}{shown}{parts.path.rstrip('/')}{query}"


def _segments(path: str) -> tuple[str, ...]:
    """The segments of a URL's ``path``, cut where it is written with a
    ``/`` and then each decoded once. A ``/`` written encoded is no
    separator to a server that routes on the path as sent, so it is
    refused. Some servers cut a parameter, from the ``;`` on, before they
    follow a ``..``, so a segment is judged by what stands before it."""
    if path and not path.startswith("/"):
        raise ValueError("not an address")
    try:
        parts = [unquote(part, errors="strict") for part in path.split("/")[1:]]
    except UnicodeDecodeError:
        raise ValueError("a path holds no byte that is no UTF-8") from None
    if any("%" in part or "\\" in part for part in parts):
        raise ValueError("a path holds no backslash and no %, once decoded")
    if any("/" in part for part in parts):
        raise ValueError("a path holds no / written encoded")
    if parts and parts[-1] == "":
        parts.pop()
    if any(part.split(";", 1)[0] in ("", ".", "..") for part in parts):
        raise ValueError("a path holds no empty, . or .. segment")
    return tuple(parts)
