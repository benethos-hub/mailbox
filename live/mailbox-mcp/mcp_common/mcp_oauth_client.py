"""The MCP SDK's own OAuth client, as an app that connects goes the way:
its tokens and its registration kept in memory, the browser of a person
signed in to the service driven through the sign-in and the consent,
and what the client asked on the way noted for the report. The way to
the MCP servers is ``Routed``: what DNS and a proxy with TLS do in
production, and nothing else. No token, code, challenge or secret is
noted or printed."""

from __future__ import annotations

import html
import re
import ssl
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx
import httpx2
from common.authorization_server import ADMIN, SERVICE, Way
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider
from mcp.shared.auth import (
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)
from pydantic import AnyUrl

# Where the app takes its code: the browser stops there, nothing listens.
BACK = "http://127.0.0.1:34499/callback"
# The parameters of the authorization request noted with their value.
NOTED = ("resource", "scope", "code_challenge_method")


class Routed(httpx2.AsyncBaseTransport):
    """A request to one of the names of ``ports`` goes as http to
    127.0.0.1 on that name's port, its Host header as it was, as DNS and a
    proxy with TLS send it in production. With ``tls`` it goes as https
    instead, the name as the TLS server name, checked against ``tls``, as
    to a proxy on this machine that ends TLS itself. A request to
    127.0.0.1 goes as it is. Any other host is an error of the check, so
    no request leaves this machine."""

    def __init__(
        self, ports: dict[str, int], tls: ssl.SSLContext | None = None
    ) -> None:
        self._ports = ports
        self._tls = tls
        self._inner = (
            httpx2.AsyncHTTPTransport(verify=tls)
            if tls is not None
            else httpx2.AsyncHTTPTransport()
        )

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        host = request.url.host
        if host in self._ports:
            url = request.url.copy_with(
                scheme="https" if self._tls is not None else "http",
                host="127.0.0.1",
                port=self._ports[host],
            )
            extensions = dict(request.extensions)
            if self._tls is not None:
                extensions["sni_hostname"] = host
            request = httpx2.Request(
                request.method,
                url,
                headers=request.headers,
                stream=request.stream,
                extensions=extensions,
            )
        elif host != "127.0.0.1":
            raise RuntimeError(f"the check asked a host off this machine: {host}")
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def plain(
    ports: dict[str, int], tls: ssl.SSLContext | None = None
) -> httpx2.AsyncClient:
    """A client without OAuth on the way of ``Routed``."""
    return httpx2.AsyncClient(transport=Routed(ports, tls), timeout=30)


@dataclass
class Kept:
    """The SDK's token storage, in memory."""

    tokens: OAuthToken | None = None
    client: OAuthClientInformationFull | None = None

    async def get_tokens(self) -> OAuthToken | None:
        return self.tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.tokens = tokens

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self.client

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.client = client_info


@dataclass
class Seen:
    """What the way showed. ``requests``: each request of the client, its
    method and its address without the query. ``challenges``: the
    ``WWW-Authenticate`` of each 401. ``asked``: the names of the
    authorization request's parameters, and the values of ``NOTED``."""

    requests: list[str] = field(default_factory=list)
    challenges: list[str] = field(default_factory=list)
    asked: dict[str, str] = field(default_factory=dict)
    back: str = ""
    # The heading and the message of the page the browser ended on,
    # where it did not get back to the app.
    ended: str = ""
    # What the consent request at the authorization server asks for.
    consent: str = ""


def oauth_client(
    url: str,
    kept: Kept,
    seen: Seen,
    browser: httpx.Client,
    ports: dict[str, int],
    *,
    tls: ssl.SSLContext | None = None,
    service: str = SERVICE,
    admin: str | None = ADMIN,
) -> httpx2.AsyncClient:
    """An HTTP client for the MCP server at ``url`` that signs in with the
    SDK's ``OAuthClientProvider``, on the way of ``Routed``. ``browser``
    is the person's, signed in to the service at ``service``: it follows
    the authorization request and allows the app on the consent page.
    ``admin`` is the authorization server's admin API, asked what the
    consent request asks for, or None where the check cannot reach it."""

    async def redirect(authorization_url: str) -> None:
        query = parse_qs(urlsplit(authorization_url).query)
        seen.asked = {name: "" for name in sorted(query)}
        for name in NOTED:
            if name in query:
                seen.asked[name] = " ".join(query[name])
        seen.back, seen.ended, seen.consent = await anyio.to_thread.run_sync(
            _walk, browser, authorization_url, service, admin
        )

    async def callback() -> AuthorizationCodeResult:
        query = parse_qs(urlsplit(seen.back).query)
        if "code" not in query:
            raise RuntimeError("the browser came back without a code")
        return AuthorizationCodeResult(
            code=query["code"][0],
            state=query.get("state", [None])[0],
            iss=query.get("iss", [None])[0],
        )

    async def note(request: httpx2.Request) -> None:
        seen.requests.append(f"{request.method} {request.url.copy_with(query=None)}")

    async def answered(response: httpx2.Response) -> None:
        if response.status_code == 401:
            seen.challenges.append(response.headers.get("www-authenticate", ""))

    provider = OAuthClientProvider(
        server_url=url,
        client_metadata=OAuthClientMetadata(
            redirect_uris=[AnyUrl(BACK)],
            client_name="Live MCP client",
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
        ),
        storage=kept,
        redirect_handler=redirect,
        callback_handler=callback,
        select_scopes=_scopes,
    )
    return httpx2.AsyncClient(
        auth=provider,
        transport=Routed(ports, tls),
        timeout=httpx2.Timeout(30, read=300),
        event_hooks={"request": [note], "response": [answered]},
    )


async def _scopes(offered: list[str]) -> list[str]:
    """The scopes the client asks for. The MCP server names none, since
    the rights are the person's. ``offline_access`` alone, for the
    refresh token the check renews with. Without a callback the SDK
    asks for every scope the authorization server lists, and warns that
    it will stop doing so."""
    return ["offline_access"]


def _walk(
    browser: httpx.Client, authorization_url: str, service: str, admin: str | None
) -> tuple[str, str, str]:
    """The person's browser from the authorization request to the app's
    address: the pages of the service and the authorization server, then
    Allow on the consent page. Where it ends elsewhere, also what that
    page says."""
    way = Way(browser, {"client_id": ""}, BACK, service)
    at = way.follow(authorization_url)
    consent = (
        _consent(admin, way.challenges.get("consent_challenge", ""))
        if admin is not None
        else "not asked: no admin API"
    )
    if way.pages and "Allow" in way.pages[-1]:
        at = way.allow(at)
    if at.startswith(BACK):
        return at, "", consent
    last = way.pages[-1] if way.pages else ""
    told = re.findall(r"<(?:h1|h2|p)[^>]*>(.*?)</(?:h1|h2|p)>", last, re.S)
    said = " | ".join(html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in told)
    return at, said[:400], consent


def _consent(admin: str, challenge: str) -> str:
    """The audience and scopes the consent request asks for, read at the
    admin API. Never the challenge."""
    if not challenge:
        return "no consent request seen"
    body = httpx.get(
        f"{admin}/admin/oauth2/auth/requests/consent",
        params={"consent_challenge": challenge},
        timeout=30,
    ).json()
    asked = ("requested_access_token_audience", "requested_scope")
    return str({k: body.get(k) for k in asked})
