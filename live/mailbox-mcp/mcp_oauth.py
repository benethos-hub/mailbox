"""Live check of the MCP server in the way oauth, against the test
authorization server and the test database of our own
(containers/test-authorization-server/, containers/test-database/),
never against another server.

    uv run python live/mailbox-mcp/mcp_oauth.py

A service of its own runs on 127.0.0.1:34480 with connected apps set
up, on a role of its own on the test database, gone at the end. It
starts two MCP servers in the way oauth, with public addresses
``https`` on names under ``.example``, and takes tokens for both. What
DNS and a proxy with TLS do in production, the way to the servers, is replaced:
a request to those names goes as http to 127.0.0.1 with its Host
header (``mcp_oauth_client.Routed``), and a request to any other host
but 127.0.0.1 is an error of the check. Every check of the SDK's client
stays. It adds the first two test accounts of ``live/.env`` to read
them, writes a draft and deletes it, and sends no mail. Then:

1. the first MCP server answers ``401`` with where to sign in, and the
   document of the protected resource without a token,
2. the MCP SDK's own client goes the way an app goes: the ``401``, the
   document, the authorization server's own document, its
   registration, the sign-in and the consent on the service's pages,
   the token,
3. with that token: the addresses it was made for, the tool list, a
   tool that reads, ``server_status``, a link to an attachment made
   and used, where the test accounts hold a PDF, and a file attached by
   a URL below the person's own address on a file server of the
   check's own on 127.0.0.1, in a draft that is deleted, and refused
   from a URL outside it and by a path,
4. the second MCP server refuses the token, made for the first,
5. an app that signs in at the second MCP server gets a token made for
   the second, which the second takes and the first refuses,
6. the authorization server renews the token of the first, and the
   renewed token goes on in the session the first opened,
7. the connection ended in the service: a link made before is gone,
   and the next request is refused.

No token, code, challenge, secret or mail content is printed. Hydra's
state of this run stays in its database until ``setup.sh`` makes it
anew.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import anyio
import httpx
from common.accounts import accounts, read_env, register_all
from common.admin import bootstrap, ui_sign_in
from common.authorization_server import ADMIN, PUBLIC, SERVICE
from common.connected_service import (
    add_authenticator,
    connected_service,
    service_settings,
    signed_in_with_code,
)
from common.processes import free_port, program, started, stop
from common.run import Run
from common.test_database import administrator, role
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp_common.mcp_caller_attach import Files, allow, check_caller_attach, file_server
from mcp_common.mcp_links import first_pdf
from mcp_common.mcp_oauth_client import Kept, Seen, oauth_client, plain
from mcp_common.mcp_session import text_of
from mcp_common.mcp_status import check_status

from benethos_mailbox_client import SyncMailboxClient

TITLE = "mcp oauth live check"
# The public addresses of the two MCP servers, on names that do not
# resolve: the check routes them to 127.0.0.1.
ONE = "https://mcp-one.example/mcp"
TWO = "https://mcp-two.example/mcp"
# How long the MCP servers hold a caller's rights, so an ended
# connection is asked about soon.
RIGHTS_SECONDS = 2
OWN_TOKENS = (
    "MAILBOX_SERVICE_TOKEN",
    "MAILBOX_SERVICE_TOKEN_FILE",
    "MAILBOX_MCP_BEARER_TOKEN",
    "MAILBOX_MCP_BEARER_TOKEN_FILE",
    "MAILBOX_MCP_ATTACH_DIRS",
    "MAILBOX_MCP_ATTACH_URLS",
)
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "live", "version": "0"},
    },
}
PING = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def start_mcp(port: int, public: str) -> subprocess.Popen[bytes]:
    """An MCP server on 127.0.0.1 that takes its public name as the Host,
    as it does behind a proxy."""
    env = {
        **{k: v for k, v in os.environ.items() if k not in OWN_TOKENS},
        "MAILBOX_SERVICE_URL": SERVICE,
        "MAILBOX_MCP_PUBLIC_URL": public,
        "MAILBOX_MCP_AUTHORIZATION_SERVER": PUBLIC,
        "MAILBOX_MCP_RIGHTS_SECONDS": str(RIGHTS_SECONDS),
        "MAILBOX_MCP_ALLOWED_HOSTS": urlsplit(public).hostname or "",
    }
    process = subprocess.Popen(
        [program("benethos-mailbox-mcp"), "oauth", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    started(process, f"http://127.0.0.1:{port}/mcp", "an MCP server")
    return process


def _error_of(challenge: str) -> str | None:
    found = re.search(r'error="([^"]*)"', challenge)
    return found.group(1) if found else None


async def check_door(run: Run, url: str, ports: dict[str, int]) -> None:
    """The 401 without a token and the document it names."""
    async with plain(ports) as web:
        refused = await web.post(url, json=INITIALIZE, headers=MCP_HEADERS)
        challenge = refused.headers.get("www-authenticate", "")
        named = re.search(r'resource_metadata="([^"]+)"', challenge)
        run.check(
            "without a token: 401 that names the document, no error",
            refused.status_code == 401
            and named is not None
            and _error_of(challenge) is None,
            challenge,
        )
        if named is None:
            return
        document = await web.get(named.group(1))
    body = document.json() if document.status_code == 200 else {}
    run.check(
        "the document names this server and the authorization server",
        body.get("resource") == url
        and body.get("authorization_servers") == [f"{PUBLIC}/"]
        and "scopes_supported" not in body,
        f"{document.status_code}, fields {sorted(body)}",
    )


async def first_session(
    run: Run,
    url: str,
    browser: httpx.Client,
    kept: Kept,
    seen: Seen,
    ports: dict[str, int],
    files: tuple[SyncMailboxClient, Files],
) -> tuple[str, str, str] | None:
    """The SDK's client signs in and works, and attaches a file from the
    person's own address. The PDF found, for a link."""
    async with (
        oauth_client(url, kept, seen, browser, ports) as http,
        streamable_http_client(url, http_client=http) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        run.check(
            "the SDK's client signs in and opens a session", kept.tokens is not None
        )
        tools = {tool.name for tool in (await session.list_tools()).tools}
        run.check(
            "the person's tools are offered",
            {"list_accounts", "server_status", "share_attachment"} <= tools,
            f"{len(tools)} tools",
        )
        listed = await session.call_tool("list_accounts", {})
        found = (listed.structured_content or {}).get("result", [])
        run.check(
            "a tool that reads answers", not listed.is_error, f"{len(found)} accounts"
        )
        token = kept.tokens.access_token if kept.tokens else ""
        made_for(run, token, seen, ONE)
        await check_status(run, session, token, "streamable-http")
        shared = await shared_links(run, session)
        if found:
            admin, server = files
            await check_caller_attach(run, session, admin, found[0]["id"], server)
        return shared


def made_for(run: Run, token: str, seen: Seen, url: str) -> None:
    """The resource the client asked for, and the addresses /v1/me names
    for the token it got."""
    connection = SyncMailboxClient(SERVICE, token).get_me().connection
    held = connection.resources if connection is not None else ()
    print(f"      the client asked for resource {seen.asked.get('resource')!r}")
    run.check(
        f"the token is made for {urlsplit(url).hostname} alone",
        held == (url,),
        f"/v1/me names {list(held)}",
    )


async def shared_links(run: Run, session: ClientSession) -> tuple[str, str, str] | None:
    """A link made by the connection and used once. Returns a second
    link, not used, as the attachment's ids and its address."""
    pdf = await first_pdf(session)
    if pdf is None:
        print("SKIP  no PDF attachment in the test accounts: no link made")
        return None
    account_id, message_id, attachment_id = pdf
    ids = {
        "account_id": account_id,
        "message_id": message_id,
        "attachment_id": attachment_id,
    }
    links = []
    for _ in range(2):
        made = await session.call_tool("share_attachment", ids)
        said = text_of(made)
        links.append(
            next((ln[5:] for ln in said.splitlines() if ln.startswith("URL: ")), "")
        )
    run.check(
        "the connection makes links to an attachment",
        all(link.startswith(f"{SERVICE}/v1/links/") for link in links),
    )
    async with httpx.AsyncClient(timeout=60) as another_service:
        used = await another_service.get(links[0])
    run.check(
        "a link is used once without a token",
        used.status_code == 200,
        f"{len(used.content)} bytes",
    )
    return links[1], account_id, message_id


def _bearer(token: str) -> dict[str, str]:
    return {**MCP_HEADERS, "Authorization": f"Bearer {token}"}


async def check_other_instance(
    run: Run, url: str, token: str, ports: dict[str, int]
) -> None:
    async with plain(ports) as web:
        answer = await web.post(url, json=INITIALIZE, headers=_bearer(token))
    challenge = answer.headers.get("www-authenticate", "")
    run.check(
        f"{urlsplit(url).hostname} refuses a token made for the other",
        answer.status_code == 401 and _error_of(challenge) == "invalid_token",
        f"{answer.status_code}",
    )


async def check_second_server(
    run: Run, browser: httpx.Client, ports: dict[str, int]
) -> None:
    """An app that signs in at the second MCP server, and its token at
    both."""
    kept, seen = Kept(), Seen()
    async with (
        oauth_client(TWO, kept, seen, browser, ports) as http,
        streamable_http_client(TWO, http_client=http) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        run.check(
            "an app signs in at the second MCP server and works there",
            kept.tokens is not None and "list_accounts" in tools,
            f"{len(tools)} tools",
        )
    token = kept.tokens.access_token if kept.tokens else ""
    made_for(run, token, seen, TWO)
    await check_other_instance(run, ONE, token, ports)


async def check_renewal(run: Run, url: str, kept: Kept, ports: dict[str, int]) -> str:
    """A session opened with the token, and a request in it with the
    token got on renewal, asked as the SDK's client asks it. Returns the
    renewed token."""
    if kept.tokens is None or kept.client is None or not kept.tokens.refresh_token:
        run.check("the SDK's client holds a token to renew", False)
        return kept.tokens.access_token if kept.tokens else ""
    async with plain(ports) as web:
        opened = await web.post(
            url, json=INITIALIZE, headers=_bearer(kept.tokens.access_token)
        )
        session = opened.headers.get("mcp-session-id", "")
        renewed = await web.post(
            f"{PUBLIC}/oauth2/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": kept.tokens.refresh_token,
                "client_id": kept.client.client_id,
                "resource": url,
            },
        )
        said = renewed.json()
        token = str(said.get("access_token", "")) if renewed.is_success else ""
        run.check(
            "the authorization server renews the token",
            bool(token) and token != kept.tokens.access_token,
            f"{renewed.status_code}, error {said.get('error')}",
        )
        if not token:
            return kept.tokens.access_token
        in_session = await web.post(
            url,
            json=PING,
            headers={
                **_bearer(token),
                "Mcp-Session-Id": session,
                "Mcp-Protocol-Version": "2025-06-18",
            },
        )
    run.check(
        "the renewed token goes on in the session",
        opened.status_code == 200 and in_session.status_code == 200,
        f"opened {opened.status_code}, in the session {in_session.status_code}",
    )
    connection = SyncMailboxClient(SERVICE, token).get_me().connection
    held = connection.resources if connection is not None else ()
    run.check(
        "the renewed token is still made for the first alone",
        held == (url,),
        f"/v1/me names {list(held)}",
    )
    return token


async def check_ended(
    run: Run,
    url: str,
    token: str,
    mailbox: SyncMailboxClient,
    kept: Kept,
    link: str | None,
    ports: dict[str, int],
) -> None:
    app = kept.client.client_id if kept.client else ""
    user = mailbox.get_me().user_id
    mailbox.end_connection(user, app or "")
    if link is not None:
        async with httpx.AsyncClient(timeout=60) as another_service:
            gone = await another_service.get(link)
        run.check(
            "a link of the ended connection is gone",
            gone.status_code == 404,
            f"{gone.status_code}",
        )
    await anyio.sleep(RIGHTS_SECONDS + 0.5)
    async with plain(ports) as web:
        answer = await web.post(url, json=INITIALIZE, headers=_bearer(token))
    run.check(
        "after the connection ended the next request is refused",
        answer.status_code == 401
        and _error_of(answer.headers.get("www-authenticate", "")) == "invalid_token",
        f"{answer.status_code}",
    )


def report(seen: Seen) -> None:
    """What the SDK's client asked on its way, without query or secret."""
    print("      the 401s it read:")
    for challenge in dict.fromkeys(seen.challenges):
        print(f"        {challenge}")
    print("      its requests until the session, in order:")
    for request in seen.requests:
        print(f"        {request}")
    print(f"      the authorization request: {seen.asked}")
    print(f"      the consent request asks for: {seen.consent}")
    if seen.back:
        print(f"      the browser ended at {urlsplit(seen.back).path}")
    if seen.ended:
        print(f"      that page says: {seen.ended}")


async def check_way(
    run: Run,
    browser: httpx.Client,
    mailbox: SyncMailboxClient,
    ports: dict[str, int],
    files: Files,
) -> None:
    print("\n== the door and the document")
    await check_door(run, ONE, ports)
    print("\n== the SDK's client, as an app goes the way")
    kept, seen = Kept(), Seen()
    try:
        shared = await first_session(
            run, ONE, browser, kept, seen, ports, (mailbox, files)
        )
    except Exception as exc:  # noqa: BLE001 - the check reports any end
        run.check("the SDK's client signs in", False, type(exc).__name__)
        report(seen)
        print(
            "      left out, as they need the first token: the token elsewhere, "
            "the second server, the renewal and the end"
        )
        return
    report(seen)
    print("\n== the token elsewhere, a second server, renewed, and ended")
    token = kept.tokens.access_token if kept.tokens else ""
    await check_other_instance(run, TWO, token, ports)
    try:
        await check_second_server(run, browser, ports)
    except Exception as exc:  # noqa: BLE001 - the check reports any end
        run.check("an app signs in at the second MCP server", False, type(exc).__name__)
    renewed = await check_renewal(run, ONE, kept, ports)
    link = shared[0] if shared else None
    await check_ended(run, ONE, renewed, mailbox, kept, link, ports)


def _person(
    env_of: dict[str, str],
) -> tuple[SyncMailboxClient, httpx.Client, Any, bytes]:
    """The first user, with an authenticator app, signed in with a code,
    and the app's secret."""
    made = bootstrap(env_of, SERVICE)
    mailbox = SyncMailboxClient(SERVICE, made.token)
    with httpx.Client(base_url=SERVICE, timeout=60, follow_redirects=True) as setup:
        ui_sign_in(setup, made.name, made.password)
        secret, step = add_authenticator(setup, made.password)
    browser, ok = signed_in_with_code(made.name, made.password, secret, step)
    if not ok:
        sys.exit("mcp_oauth: the person could not sign in with a code")
    return mailbox, browser, made, secret


def main() -> int:
    env = read_env()
    admin_db = administrator(env)
    run = Run()
    try:
        httpx.get(f"{ADMIN}/health/ready", timeout=5).raise_for_status()
    except httpx.HTTPError:
        sys.exit("mcp_oauth: the test authorization server does not answer")
    ports = {urlsplit(ONE).hostname or "": free_port()}
    ports[urlsplit(TWO).hostname or ""] = free_port()
    folder = Path(tempfile.mkdtemp(prefix="mailbox-mcp-oauth-"))
    with role(admin_db) as on:
        password = folder / f"{on.name}.password"
        password.write_text(on.password, encoding="utf-8")
        process = connected_service(folder, on.url, password, [ONE, TWO])
        servers: list[subprocess.Popen[bytes]] = []
        try:
            env_of = service_settings(folder, on.url, password, [ONE, TWO])
            mailbox, browser, made, secret = _person(env_of)
            register_all(run, mailbox, env, accounts(env)[:2])
            servers = [
                start_mcp(port, public)
                for public, port in zip((ONE, TWO), ports.values(), strict=True)
            ]
            try:
                with file_server() as files:
                    me = mailbox.get_me().user_id
                    allow(browser, me, files, made.password, secret)
                    anyio.run(check_way, run, browser, mailbox, ports, files)
            finally:
                browser.close()
        finally:
            for server in servers:
                stop(server)
            process.terminate()
            process.wait(timeout=30)
            time.sleep(0.5)
    print(TITLE)
    return run.finish()


if __name__ == "__main__":
    raise SystemExit(main())
