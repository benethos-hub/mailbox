"""Which tokens a way lets in: an API token in pass-through, the token
of a connection made for this instance's address in the way oauth."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from ..service import Me


@dataclass(frozen=True, slots=True)
class Way:
    """Which tokens let a caller in. Without ``resource`` the way is
    pass-through: an API token, never the token of a connected app. With
    it the way is oauth: the token of a connection whose addresses hold
    ``resource``, so a token made for another instance in front of the
    same service is not taken here."""

    resource: str | None = None

    @property
    def oauth(self) -> bool:
        return self.resource is not None

    def refuses(self, me: Me | None, api_token: bool) -> str | None:
        """Why the token /v1/me answered ``me`` for is not let in, or
        None. ``api_token`` holds for an API token of the service."""
        connection = me.connection if me is not None else None
        if self.resource is None:
            if connection is None:
                return None
            return "the token of a connected app, in pass-through"
        if connection is None:
            if api_token:
                return "an API token, in the way oauth"
            return "the service named no connection for it"
        wanted = comparable(self.resource)
        if wanted not in {comparable(held) for held in connection.resources}:
            return "the token of a connection made for another address"
        return None


# The port a scheme goes to when its address names none.
_DEFAULT_PORTS = {"http": 80, "https": 443}


def comparable(address: str) -> str:
    """``address`` as two addresses of one resource compare: scheme and
    host in lower case, the host in ASCII, without the scheme's default
    port and a slash at the end, path and query as written. Unchanged
    when it cannot be taken apart. A copy of the service's
    ``_comparable`` in ``domain/connect/rules.py``, which the service
    matches the address an app asked for with, and which drops the
    default port here as well, since the document of the protected
    resource leaves it out."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return address
    host = parts.hostname
    if host is None:
        return address
    host = _in_ascii(host.rstrip("."))
    if ":" in host:
        host = f"[{host}]"
    scheme = parts.scheme.lower()
    shown = "" if port is None or port == _DEFAULT_PORTS.get(scheme) else f":{port}"
    query = f"?{parts.query}" if parts.query else ""
    return f"{scheme}://{host}{shown}{parts.path.rstrip('/')}{query}"


def _in_ascii(host: str) -> str:
    """``host`` in ASCII, or as it is written when the codec cannot write
    it, such as an address with a colon or an empty label."""
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host
