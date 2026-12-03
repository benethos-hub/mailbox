"""Addresses taken apart: those of ``MAILBOX_MCP_ATTACH_URLS``, and a
URL a tool is given, held to them part by part."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

# The hosts an address may name over plain http: this machine.
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True, slots=True)
class Address:
    """A URL taken apart: an address of ``MAILBOX_MCP_ATTACH_URLS``, or a
    URL a tool is given, held to those. The host in small letters, the
    port also where the URL leaves it out, the path decoded once and cut
    into its segments."""

    scheme: str
    host: str
    port: int
    path: tuple[str, ...]

    def covers(self, other: Address) -> bool:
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


def address(value: str, *, query: bool = False) -> Address:
    """``value`` taken apart, else ValueError with the rule it breaks, never
    the value. http or https, a host, no user name and no fragment, a query
    only where ``query`` allows it. The path holds no backslash, no ``.``
    or ``..`` segment, no empty one but at its end, and no ``%`` once
    decoded."""
    if any(char.isspace() or ord(char) < 32 for char in value):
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
    return Address(
        scheme, found.hostname, port or _PORTS[scheme], _segments(found.path)
    )


def _segments(path: str) -> tuple[str, ...]:
    """The segments of a URL's ``path``, cut where it is written with a
    ``/`` and then each decoded once. A ``/`` written encoded is no
    separator to a server that routes on the path as sent, so it is
    refused."""
    if path and not path.startswith("/"):
        raise ValueError("not an address")
    parts = [unquote(part) for part in path.split("/")[1:]]
    if any("%" in part or "\\" in part for part in parts):
        raise ValueError("a path holds no backslash and no %, once decoded")
    if any("/" in part for part in parts):
        raise ValueError("a path holds no / written encoded")
    if parts and parts[-1] == "":
        parts.pop()
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("a path holds no empty, . or .. segment")
    return tuple(parts)
