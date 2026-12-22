"""Where the service is and the token that opens it: read from the
environment or given, and checked before a client is made. Nothing here
sends anything."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field

import httpx

from .errors import ConfigurationError

DEFAULT_URL = "http://127.0.0.1:8080"
URL_ENV = "MAILBOX_SERVICE_URL"
TOKEN_ENV = "MAILBOX_SERVICE_TOKEN"
# Allows http to a host other than this machine, e.g. between containers.
ALLOW_HTTP_ENV = "MAILBOX_SERVICE_ALLOW_HTTP"


def service_url() -> str:
    """The service's address: ``MAILBOX_SERVICE_URL``, else the default."""
    return (os.environ.get(URL_ENV) or DEFAULT_URL).rstrip("/")


@dataclass(frozen=True, slots=True)
class Environment:
    """What the environment says about the service, read at one moment:
    its address, the token, and whether http may go to another machine.
    Unchecked: a client checks it when it is made. Its repr leaves the
    token out."""

    url: str
    token: str = field(repr=False)
    allow_http: bool


def from_environment() -> Environment:
    """``MAILBOX_SERVICE_URL``, ``MAILBOX_SERVICE_TOKEN`` and
    ``MAILBOX_SERVICE_ALLOW_HTTP`` as they are now. A client made without
    them reads them here. A program that makes clients for a long time,
    such as the MCP server, reads them once."""
    allowed = os.environ.get(ALLOW_HTTP_ENV, "").strip().lower()
    return Environment(
        url=service_url(),
        token=os.environ.get(TOKEN_ENV, ""),
        allow_http=allowed in ("1", "true", "yes"),
    )


@dataclass(frozen=True, slots=True)
class Connection:
    """Where the service is and the token that opens it, checked. Its
    repr leaves the headers out, which carry the token."""

    base_url: str
    headers: dict[str, str] = field(repr=False)

    @property
    def trust_env(self) -> bool:
        """Whether a proxy of the environment may carry the requests: over
        https only. Over http the token would reach the proxy in clear,
        and the service is on this machine or a network named trusted."""
        return httpx.URL(self.base_url).scheme == "https"


def connection(
    base_url: str | None, token: str | None, allow_http: bool | None
) -> Connection:
    """Raises without a token, for one no header can carry, and when the
    URL would carry the token unencrypted to another machine, unless
    ``allow_http`` (else ``MAILBOX_SERVICE_ALLOW_HTTP``) says so. The
    blanks and line breaks around a token, as a paste brings them, are
    taken off."""
    found = from_environment()
    url = (base_url or found.url).rstrip("/")
    if allow_http is None:
        allow_http = found.allow_http
    _check_url(url, allow_http)
    token = (token if token is not None else found.token).strip()
    if not token:
        raise ConfigurationError(
            f"{TOKEN_ENV} is not set. Make a token on your user's page in "
            "the service's UI and set it."
        )
    if not all("!" <= char <= "~" for char in token):
        # Not repeated, and named here: httpx would refuse the header as if
        # the service were not there.
        raise ConfigurationError(f"{TOKEN_ENV} holds a character no token has")
    return Connection(url, {"Authorization": f"Bearer {token}"})


def _check_url(url: str, allow_http: bool) -> None:
    """https anywhere, http to this machine, or anywhere when allowed.
    Never a user or password in it: the address is named in errors, which
    reach a model and its logs."""
    try:
        parts = httpx.URL(url)
    except httpx.InvalidURL:
        # Not repeated: what cannot be read may still carry a password.
        raise ConfigurationError(f"{URL_ENV} is not a URL") from None
    if parts.userinfo:
        raise ConfigurationError(f"{URL_ENV} must not carry a user or password")
    if parts.query or parts.fragment or "?" in url or "#" in url:
        # Not repeated: some put a token there.
        raise ConfigurationError(f"{URL_ENV} must not carry a query or fragment")
    if parts.scheme == "https" and parts.host:
        return
    if parts.scheme != "http" or not parts.host:
        # Not repeated: it may carry a password httpx did not read as one.
        raise ConfigurationError(f"{URL_ENV} must be an http or https URL")
    if allow_http or _loopback(parts.host):
        return
    raise ConfigurationError(
        f"{URL_ENV} is http to {parts.host}, so the token would travel "
        f"unencrypted. Use https, or set {ALLOW_HTTP_ENV}=1 for a network you "
        "trust, such as between containers."
    )


def _loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
