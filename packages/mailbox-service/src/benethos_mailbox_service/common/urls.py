"""URLs, read one way: where they point and what of them goes on. Host
names alone are ``hosts``."""

from __future__ import annotations

from urllib.parse import urlsplit

from benethos_mailbox_common.values import urls

from .hosts import is_loopback_host


def host_of(url: str) -> str | None:
    """The host ``url`` names, lower case. None when it names none or is
    no URL. Enough to name a URL in the log, which must not hold the whole
    of it: a path or a query may carry a key."""
    try:
        return urlsplit(url).hostname or None
    except ValueError:
        return None


def is_loopback(url: str) -> bool:
    """Whether ``url`` names this computer: localhost or a loopback
    address."""
    return is_loopback_host(host_of(url) or "")


def plain_http_refused(url: str, allow_http: bool) -> bool:
    """Whether ``url`` is plain HTTP to another host while that is not
    allowed, or names no host, or is no http or https address. Asked at
    start, of the settings, and before each request to a service beside
    this one."""
    if not host_of(url):
        return True
    scheme = urlsplit(url).scheme
    if scheme == "https":
        return False
    return scheme != "http" or not (allow_http or is_loopback(url))


def allowed_fetch_address(value: str) -> str:
    """``value`` as an address a file may be fetched from, by the rules
    the MCP server compares a URL by: https, http for 127.0.0.1, ::1 and
    localhost alone, a host, no user, query or fragment. Else ValueError
    with the rule it breaks, never the value."""
    found = urls.fetch_address(value)
    if found.scheme == "http" and found.host not in urls.LOOPBACK:
        raise ValueError(
            "an address is https, http only for 127.0.0.1, ::1 or localhost"
        )
    return value


def resource_address(value: str) -> str:
    """``value`` as the public address of an MCP server: https, a host, no
    user, query or fragment. Else ValueError with the rule it breaks, never
    the value."""
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError("an address holds no blank or control character")
    if not host_of(value) or urlsplit(value).scheme != "https":
        raise ValueError("an address is https and names a host")
    if "@" in urlsplit(value).netloc:
        raise ValueError("an address names no user")
    if "?" in value or "#" in value:
        raise ValueError("an address has no query and no fragment")
    return value


def path_and_query(url: str) -> str:
    """The path of ``url`` with its query, without the scheme and the
    host: ``/a/b?c=d``."""
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path
