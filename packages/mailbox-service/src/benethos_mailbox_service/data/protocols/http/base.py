"""What both HTTP wrappers share: the client as this service configures
it, a request pinned to a checked address, a body read up to a limit,
and a failure to reach a host as this project's error."""

from __future__ import annotations

from collections.abc import Mapping

import httpx

from ....errors import (
    AccountChangedError,
    OutcomeUnknownError,
    ProviderError,
    ProviderUnavailableError,
)
from ..transport import system_context


def new_client(
    transport: httpx.AsyncBaseTransport | None, timeout: float
) -> httpx.AsyncClient:
    """Certificates verified against the CAs of the system,
    ``SSL_CERT_FILE`` included, as for every protocol: one store for every
    connection. No proxy from the environment, redirects left to the
    caller."""
    return httpx.AsyncClient(
        transport=transport,
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
        verify=system_context(),
    )


def pinned_request(
    client: httpx.AsyncClient,
    method: str,
    target: httpx.URL,
    host: str,
    address: str,
    *,
    headers: Mapping[str, str] | None = None,
    content: bytes | None = None,
) -> httpx.Request:
    """A request for ``target`` sent to ``address``, the address that was
    checked: the name is not resolved again. The Host header and SNI keep
    ``host``, so the certificate is checked against the name."""
    return client.build_request(
        method,
        target.copy_with(host=address),
        content=content,
        headers={**(headers or {}), "Host": target.netloc.decode("ascii")},
        extensions={"sni_hostname": host} if target.scheme == "https" else {},
    )


async def read_capped(response: httpx.Response, host: str, max_bytes: int) -> bytes:
    """The body, refused once it grows past ``max_bytes``."""
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > max_bytes:
            raise ProviderError(
                f"the answer of {host} is larger than {max_bytes} bytes"
            )
    return bytes(body)


def parse_url(url: str) -> httpx.URL:
    """``url`` parsed, or a ProviderError: what a user or a provider gave us
    is data, and data that is no URL must not crash the request."""
    try:
        return httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise ProviderError(f"not a URL: {exc}") from None


def wire_host(target: httpx.URL) -> str:
    """The host of ``target`` as it goes on the wire: ASCII, lower case."""
    return target.raw_host.decode("ascii").lower()


def still_open(client: httpx.AsyncClient) -> None:
    """Refuse a request on a client that was closed under it: the adapter
    of an account closes when the account changes, while an operation of
    several steps may still hold it."""
    if client.is_closed:
        raise AccountChangedError


# Failures once the request went out: the server may have done what it
# asked, and whether it did cannot be told.
AFTER_SENDING = (
    httpx.ReadTimeout,
    httpx.ReadError,
    httpx.RemoteProtocolError,
    # An answer came, in an encoding that does not decode.
    httpx.DecodingError,
    httpx.InvalidURL,
)
# What a request raises when it fails. httpx reads the address of a
# redirect also where it follows none, and one such as ``mailto:x`` is an
# error outside its own family.
FAILED = (httpx.HTTPError, httpx.InvalidURL)


def unreachable(
    exc: httpx.HTTPError | httpx.InvalidURL, host: str
) -> ProviderUnavailableError:
    """The failure named by its kind alone, never by the request: a URL
    may carry a token. One once the request went out is an
    ``OutcomeUnknownError``, which a caller sees as any other."""
    kind = (
        OutcomeUnknownError
        if isinstance(exc, AFTER_SENDING)
        else (ProviderUnavailableError)
    )
    if isinstance(exc, httpx.TimeoutException):
        return kind(f"{host} did not answer in time")
    return kind(f"{host} is not reachable: {type(exc).__name__}")
