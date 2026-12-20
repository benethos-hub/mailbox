"""URLs, read one way: where they point and what of them goes on. Host
names alone are ``hosts``."""

from __future__ import annotations

from urllib.parse import urlsplit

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


def path_and_query(url: str) -> str:
    """The path of ``url`` with its query, without the scheme and the
    host: ``/a/b?c=d``."""
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path
