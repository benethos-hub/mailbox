"""JSON to a service beside this one, at an address from the settings,
such as the admin API of an authorization server on the same network.

The address comes from the operator, never from a caller. HTTPS, or
HTTP to this computer, or HTTP to another host where the settings allow
it, as between containers on one network. Certificates verified, no
proxy from the environment, no redirect followed, a timeout and a size
limit. Any answer, whatever its status, goes back to the caller."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from ....common.urls import host_of, is_loopback
from ....errors import ProviderError
from .api import Answer
from .base import new_client, parse_url, read_capped, unreachable

TIMEOUT = 10.0
# An answer of an admin API: a list of a user's connections at most.
MAX_BYTES = 1024 * 1024


def plain_http_refused(url: str, allow_http: bool) -> bool:
    """Whether ``url`` is plain HTTP to another host while that is not
    allowed, or names no host. Asked at start and before each request."""
    try:
        scheme = httpx.URL(url).scheme
    except httpx.InvalidURL:
        return True
    if not host_of(url):
        return True
    if scheme == "https":
        return False
    return scheme != "http" or not (allow_http or is_loopback(url))


class BesideClient:
    def __init__(
        self,
        allow_http: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = TIMEOUT,
        max_bytes: int = MAX_BYTES,
    ) -> None:
        self._allow_http = allow_http
        self._client = new_client(transport, timeout)
        self._max_bytes = max_bytes

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        form: Mapping[str, str] | None = None,
        json_body: Any = None,
    ) -> Answer:
        target = parse_url(url)
        if plain_http_refused(url, self._allow_http):
            raise ProviderError(f"refused to call {target.host} without HTTPS")
        request = self._client.build_request(
            method,
            target,
            params=dict(params) if params else None,
            data=dict(form) if form is not None else None,
            json=json_body,
        )
        try:
            response = await self._client.send(request, stream=True)
            try:
                body = await read_capped(response, target.host, self._max_bytes)
            finally:
                await response.aclose()
        except httpx.HTTPError as exc:
            raise unreachable(exc, target.host) from None
        return Answer(response.status_code, body, dict(response.headers))

    async def close(self) -> None:
        await self._client.aclose()
