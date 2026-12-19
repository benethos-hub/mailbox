"""What a connection may, decided without the network (CONCEPT 7.9):
which app may start, what its token is for, and how its name is shown.
Whether a user may connect is ``ConnectionAuth.refusal`` of ``domain/auth``.

An app's name and addresses come from whoever registered it: text of a
stranger. Its addresses are taken apart and compared by their host,
never by a prefix of the text, and its name decides nothing."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from urllib.parse import SplitResult, urlsplit

from ...common.hosts import ascii_host, is_loopback_host, unicode_host

# The longest name of an app shown, in characters.
MAX_APP_NAME = 80
NO_ADDRESS = "it names no address to go back to"
OTHER_HOST = "it goes back to a host this service does not allow"


def _parts(address: str) -> SplitResult | None:
    """``address`` taken apart, None when it cannot be or names a user,
    a password or a fragment, which no address to go back to carries."""
    try:
        parts = urlsplit(address)
        parts.port  # noqa: B018 - raises ValueError for a port out of range
    except ValueError:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if parts.fragment or "#" in address or not parts.hostname:
        return None
    return parts


def allowed_address(address: str, hosts: Collection[str], loopback: bool) -> bool:
    """Whether an app may go back to ``address``: over HTTPS to one of
    ``hosts``, on its default port, or with ``loopback`` over HTTP to
    this computer on any port, as a program on a person's own computer
    does."""
    parts = _parts(address)
    if parts is None or parts.hostname is None:
        return False
    host = parts.hostname
    if parts.scheme == "https":
        return parts.port is None and ascii_host(host) in hosts
    if parts.scheme == "http" and loopback:
        return is_loopback_host(host)
    return False


def app_refusal(
    redirects: Iterable[str], hosts: Collection[str], loopback: bool
) -> str | None:
    """Why an app may not start, None when it may: every address it
    registered to go back to must be allowed. One that is not refuses
    the app."""
    addresses = list(redirects)
    if not addresses:
        return NO_ADDRESS
    if all(allowed_address(a, hosts, loopback) for a in addresses):
        return None
    return OTHER_HOST


def _comparable(address: str) -> str:
    parts = _parts(address)
    if parts is None or parts.hostname is None:
        return address
    port = f":{parts.port}" if parts.port is not None else ""
    path = parts.path.rstrip("/")
    query = f"?{parts.query}" if parts.query else ""
    host = ascii_host(parts.hostname) or parts.hostname
    return f"{parts.scheme.lower()}://{host}{port}{path}{query}"


def audience_for(asked: Iterable[str], resources: Collection[str]) -> str | None:
    """The address a token is for: the one the app asked for when it is
    one of ``resources``, else the one address set when the app asked
    for none and only one is set. None refuses the request. Addresses
    are compared without the case of scheme and host and without a
    slash at the end."""
    wanted = [a for a in asked if a]
    if not wanted:
        return next(iter(resources)) if len(resources) == 1 else None
    known = {_comparable(r): r for r in resources}
    for address in wanted:
        if _comparable(address) in known:
            return known[_comparable(address)]
    return None


def app_name(name: str, fallback: str) -> str:
    """The name an app gave itself, to show: no control characters, at
    most ``MAX_APP_NAME`` characters. ``fallback``, its id, when nothing
    is left."""
    shown = "".join(c for c in name if c.isprintable()).strip()
    if len(shown) > MAX_APP_NAME:
        shown = shown[: MAX_APP_NAME - 1].rstrip() + "…"
    return shown or fallback


def app_hosts(redirects: Iterable[str]) -> list[str]:
    """The hosts an app goes back to, as a person reads them, each once
    and in order."""
    seen: list[str] = []
    for address in redirects:
        parts = _parts(address)
        if parts is None or parts.hostname is None:
            continue
        host = unicode_host(parts.hostname)
        if host not in seen:
            seen.append(host)
    return seen
