"""Live check of the production folder with connected apps
(containers/production/mailbox-service-with-mcp-connector/), set up once
for real, as its README says, and removed again.

    uv run python live/mailbox-mcp/mcp_production.py [--published] [--keep]
    uv run python live/mailbox-mcp/mcp_production.py --public HOST
    uv run python live/mailbox-mcp/mcp_production.py --down

The Docker host is the shell ``LIVE_DOCKER_SHELL`` of ``live/.env``
names, such as ``wsl -u root --``, or this machine. The project's ports
are asked on this machine, so another one is no Docker host for it. The
folder goes into ``~/mailbox-production-check`` there, as the project
``mailbox-production-check``, its ports on 127.0.0.1 alone: Caddy on
36443 with a certificate of its own authority, the service on 36080.
The images are built from the checkout, or with ``--published`` are
those of the version of the checkout. The address
``https://production-check.example`` is routed to Caddy's port by the
check itself, so no request leaves this machine but the service's to
the mail server of the test accounts.

It adds the first two test accounts of ``live/.env`` through the API and
reads only their list and their folders: no mail is opened, marked,
sent, moved or deleted. Then:

1. the ports of the project are on 127.0.0.1 alone, and no secret of
   the setup is open to the group or others of the Docker host,
2. through Caddy: the MCP server's ``401`` and the document it names,
   Hydra's document, and no admin API,
3. the first administrator from the one-time password of ``setup.sh``,
   with a password and an authenticator app of its own,
4. the MCP SDK's own client signs in through Caddy, and the tools read,
5. Hydra, the service and the MCP instance restarted: the same token
   works on, and renews,
6. Hydra's janitor: the connection works on,
7. Hydra's database dumped and restored as the README says: the
   connection works on, and renews,
8. the connection ended: the next request is refused.

Everything is removed at the end, also after a failure: the project
with its volumes, its folder with the secrets, the images built.
``--keep`` leaves it, ``--down`` removes it later. ``--public HOST``
sets the folder up for that address and stops after the setup, for a
person to add the connector from an assistant through a proxy in front
of Caddy's port. ``setup.log`` beside it keeps all ``setup.sh``
printed, the recovery key and the one-time password among it. Nothing
of it is shown, and no token, code or secret.
"""

from __future__ import annotations

import argparse
import re
import secrets
import ssl
import sys
import tomllib
from typing import Any

import anyio
import httpx
from common.accounts import accounts, read_env, register_all
from common.admin import csrf_of, ui_sign_in, ui_token
from common.connected_service import add_authenticator, now_code
from common.page import field
from common.run import Run
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthToken
from mcp_common import production_folder as folder
from mcp_common.mcp_oauth_client import Kept, Seen, oauth_client, plain

from benethos_mailbox_client import SyncMailboxClient

TITLE = "mcp production live check"
DOMAIN = "production-check.example"
PUBLIC = f"https://{DOMAIN}"
MCP = f"{PUBLIC}/mcp/connector"
SERVICE = f"http://127.0.0.1:{folder.SERVICE_PORT}"
PORTS = {DOMAIN: folder.CADDY_PORT}
RESTARTED = "hydra-public hydra-admin mailbox-service mcp-connector"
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
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


class Door(httpx.BaseTransport):
    """The person's browser to the project's Caddy: the address goes to
    127.0.0.1 on Caddy's port, its name as the TLS server name. Any other
    host is an error of the check."""

    def __init__(self, tls: ssl.SSLContext) -> None:
        self._inner = httpx.HTTPTransport(verify=tls)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != DOMAIN:
            raise RuntimeError(f"the check asked another host: {request.url.host}")
        routed = httpx.Request(
            request.method,
            request.url.copy_with(host="127.0.0.1", port=folder.CADDY_PORT),
            headers=request.headers,
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": DOMAIN},
        )
        return self._inner.handle_request(routed)

    def close(self) -> None:
        self._inner.close()


def browser_of(tls: ssl.SSLContext) -> httpx.Client:
    return httpx.Client(
        base_url=PUBLIC, transport=Door(tls), timeout=60, follow_redirects=True
    )


def check_ports(run: Run, host: folder.DockerHost) -> None:
    found = folder.published(host)
    wanted = {("127.0.0.1", str(folder.CADDY_PORT))}
    wanted.add(("127.0.0.1", str(folder.SERVICE_PORT)))
    run.check(
        "the project publishes its two ports on 127.0.0.1 alone",
        set(found) == wanted,
        ", ".join(f"{a}:{p}" for a, p in sorted(set(found))),
    )


async def check_door(run: Run, tls: ssl.SSLContext) -> None:
    async with plain(PORTS, tls) as web:
        refused = await web.post(MCP, json=INITIALIZE, headers=MCP_HEADERS)
        named = re.search(
            r'resource_metadata="([^"]+)"', refused.headers.get("www-authenticate", "")
        )
        run.check(
            "through Caddy, the MCP server answers 401 and names its document",
            refused.status_code == 401 and named is not None,
            f"{refused.status_code}",
        )
        document = await web.get(named.group(1)) if named else None
        body = document.json() if document and document.status_code == 200 else {}
        run.check(
            "the document names the instance and Hydra at the public address",
            body.get("resource") == MCP
            and body.get("authorization_servers") == [f"{PUBLIC}/"],
            f"fields {sorted(body)}",
        )
        hydra = await web.get(f"{PUBLIC}/.well-known/oauth-authorization-server")
        said = hydra.json() if hydra.status_code == 200 else {}
        run.check(
            "Hydra's document names the public address and the registration",
            said.get("issuer") == f"{PUBLIC}/"
            and said.get("registration_endpoint") == f"{PUBLIC}/oauth2/register",
            f"{hydra.status_code}",
        )
        admin = await web.get(f"{PUBLIC}/admin/clients")
        run.check(
            "Hydra's admin API is not public",
            admin.status_code == 404,
            f"{admin.status_code}",
        )


def first_admin(
    run: Run, tls: ssl.SSLContext, one_time: str
) -> tuple[str, str, bytes, int]:
    """admin signs in with the one-time password, chooses one of its own,
    makes a token and adds an authenticator app. Its password, the
    token, the app's key and the step of the code used."""
    own = secrets.token_urlsafe(18)
    with browser_of(tls) as browser:
        asked = ui_sign_in(browser, "admin", one_time)
        changed = browser.post(
            "/ui/password",
            data={
                "csrf_token": csrf_of(asked.text),
                "current_password": one_time,
                "new_password": own,
                "repeat_password": own,
            },
        )
        ok = asked.url.path == "/ui/password" and "Password changed." in changed.text
        run.check("admin signs in with the one-time password of setup.sh", ok)
        if not ok:
            return own, "", b"", 0
        token = ui_token(browser, "live check")
        secret, step = add_authenticator(browser, own)
    return own, token, secret, step


def signed_in(
    tls: ssl.SSLContext, password: str, secret: bytes, after: int
) -> tuple[httpx.Client, bool]:
    """A new browser of admin, signed in with the password and a code."""
    browser = browser_of(tls)
    asked = ui_sign_in(browser, "admin", password)
    code, _ = now_code(secret, after)
    done = browser.post(
        "/ui/login/code",
        data={"code": code, "nonce": field(asked.text, "nonce") or ""},
    )
    return browser, done.url.path == "/ui"


async def first_session(
    run: Run, browser: httpx.Client, kept: Kept, tls: ssl.SSLContext
) -> None:
    async with (
        oauth_client(
            MCP, kept, Seen(), browser, PORTS, tls=tls, service=PUBLIC, admin=None
        ) as http,
        streamable_http_client(MCP, http_client=http) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        run.check(
            "the SDK's client signs in through Caddy and opens a session",
            kept.tokens is not None,
        )
        tools = {tool.name for tool in (await session.list_tools()).tools}
        run.check(
            "the person's tools are offered",
            {"list_accounts", "list_folders"} <= tools,
            f"{len(tools)} tools",
        )
        listed = await session.call_tool("list_accounts", {})
        found: list[dict[str, Any]] = (listed.structured_content or {}).get(
            "result", []
        )
        run.check(
            "list_accounts answers",
            not listed.is_error and bool(found),
            f"{len(found)}",
        )
        if found:
            folders = await session.call_tool(
                "list_folders", {"account_id": found[0]["id"]}
            )
            run.check("list_folders answers", not folders.is_error)


def made_for(run: Run, token: str, what: str) -> None:
    connection = SyncMailboxClient(SERVICE, token).get_me().connection
    held = connection.resources if connection is not None else ()
    run.check(f"{what} is made for the instance", held == (MCP,), f"{list(held)}")


async def answer(token: str, tls: ssl.SSLContext) -> tuple[int, str]:
    """The MCP instance's status for ``initialize`` with the token, and
    the error its challenge names."""
    async with plain(PORTS, tls) as web:
        said = await web.post(
            MCP,
            json=INITIALIZE,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
        )
    found = re.search(r'error="([^"]*)"', said.headers.get("www-authenticate", ""))
    return said.status_code, found.group(1) if found else ""


async def renewed(run: Run, kept: Kept, tls: ssl.SSLContext, after: str) -> str:
    """The token renewed at Hydra through Caddy, as the SDK's client
    renews it, and kept as the client keeps it."""
    if kept.tokens is None or kept.client is None or not kept.tokens.refresh_token:
        run.check("the SDK's client holds a token to renew", False)
        return ""
    async with plain(PORTS, tls) as web:
        done = await web.post(
            f"{PUBLIC}/oauth2/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": kept.tokens.refresh_token,
                "client_id": kept.client.client_id,
                "resource": MCP,
            },
        )
    token = str(done.json().get("access_token", "")) if done.is_success else ""
    ok = run.check(
        f"after {after} Hydra renews the token through Caddy",
        bool(token) and token != kept.tokens.access_token,
        f"{done.status_code}",
    )
    if ok:
        kept.tokens = OAuthToken.model_validate(done.json())
    return token


async def check_way(
    run: Run,
    host: folder.DockerHost,
    tls: ssl.SSLContext,
    one_time: str,
    env: dict[str, str],
) -> None:
    print("\n== the door")
    await check_door(run, tls)
    print("\n== the person and the test accounts")
    password, token, secret, step = await anyio.to_thread.run_sync(
        first_admin, run, tls, one_time
    )
    if not token:
        return
    mailbox = SyncMailboxClient(SERVICE, token)
    register_all(run, mailbox, env, accounts(env)[:2])
    browser, ok = await anyio.to_thread.run_sync(signed_in, tls, password, secret, step)
    run.check("admin signs in with an authenticator code", ok)
    print("\n== the SDK's client through Caddy")
    kept = Kept()
    try:
        await first_session(run, browser, kept, tls)
    except Exception as exc:  # noqa: BLE001 - the check reports any end
        run.check("the SDK's client signs in", False, type(exc).__name__)
        return
    finally:
        browser.close()
    first = kept.tokens.access_token if kept.tokens else ""
    made_for(run, first, "the token")
    print("\n== restarted, renewed, the janitor, ended")
    run.check(
        "Hydra, the service and the MCP instance restart",
        await anyio.to_thread.run_sync(folder.restart, host, RESTARTED),
    )
    status, _ = await answer(first, tls)
    run.check("the same token works after the restart", status == 200, f"{status}")
    token = await renewed(run, kept, tls, "the restart")
    status, _ = await answer(token, tls)
    run.check("the renewed token works", status == 200, f"{status}")
    made_for(run, token, "the renewed token")
    run.check(
        "Hydra's janitor runs", await anyio.to_thread.run_sync(folder.janitor, host)
    )
    status, _ = await answer(token, tls)
    run.check("the connection works after the janitor", status == 200, f"{status}")
    restored, failed = await anyio.to_thread.run_sync(folder.hydra_restored, host)
    run.check("Hydra's database is dumped and restored", restored, failed)
    status, _ = await answer(token, tls)
    run.check("the token works after Hydra's restore", status == 200, f"{status}")
    token = await renewed(run, kept, tls, "the restore")
    status, _ = await answer(token, tls)
    run.check("the token renewed after the restore works", status == 200, f"{status}")
    app = kept.client.client_id if kept.client else ""
    mailbox.end_connection(mailbox.get_me().user_id, app)
    await anyio.sleep(3)
    status, error = await answer(token, tls)
    run.check(
        "after the connection ended the next request is refused",
        status == 401 and error == "invalid_token",
        f"{status} {error}",
    )


def version() -> str:
    project = ROOT_PYPROJECT.read_text("utf-8")
    return str(tomllib.loads(project)["project"]["version"])


ROOT_PYPROJECT = folder.ROOT / "packages" / "mailbox-service" / "pyproject.toml"


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("--published", action="store_true", help="the published images")
    parser.add_argument("--keep", action="store_true", help="leave the project")
    parser.add_argument("--public", metavar="HOST", help="set up for HOST, then stop")
    parser.add_argument("--down", action="store_true", help="remove a kept project")
    return parser.parse_args()


def prepared(
    run: Run, host: folder.DockerHost, args: argparse.Namespace
) -> tuple[bool, str]:
    """The images, the folder and its setup. Whether images were built,
    and the one-time password of admin."""
    built = False
    if args.published:
        tag = version()
    else:
        failed = folder.build(host)
        built = True
        run.check(
            "the two images build from the checkout", not failed, ", ".join(failed)
        )
        tag = folder.TAG
    domain = args.public or DOMAIN
    sent = folder.send(host, domain, tag, loopback=not args.public)
    run.check("the folder's files reach the Docker host", sent)
    done, one_time = folder.setup(host, keep_log=bool(args.public))
    run.check("setup.sh sets the folder up", done)
    found = folder.open_to_others(host)
    run.check(
        "no secret of the setup is open to the group or others",
        found == [],
        "the host could not tell"
        if found is None
        else ", ".join(f"{path} {mode}" for mode, path in found),
    )
    run.check("setup.sh prints a one-time password for admin", bool(one_time))
    check_ports(run, host)
    return built, one_time


def main() -> int:
    args = arguments()
    env = read_env()
    host = folder.DockerHost(env.get("LIVE_DOCKER_SHELL", ""))
    if args.down:
        removed = folder.remove(host, built=True)
        print("removed" if removed else "something of the project is left")
        return 0 if removed else 1
    if folder.exists(host):
        sys.exit("mcp_production: a project of this check is there: --down removes it")
    run = Run()
    built = False
    keep = args.keep or bool(args.public)
    try:
        built, one_time = prepared(run, host, args)
        if args.public:
            print(f"\nSet up for https://{args.public}/mcp/connector.")
            print(f"Caddy listens on 127.0.0.1:{folder.CADDY_PORT} alone, with a")
            print("certificate of its own authority. The recovery key and the")
            print(f"one-time password of admin are in ~/{folder.HOME_FOLDER}/setup.log")
            print("on the Docker host. --down removes it all.")
        elif not run.failures:
            pem = folder.root_certificate(host)
            run.check("Caddy's own authority is read", bool(pem))
            tls = ssl.create_default_context(cadata=pem)
            anyio.run(check_way, run, host, tls, one_time, env)
    finally:
        if not keep:
            run.check("the project is removed", folder.remove(host, built))
    print(TITLE)
    return run.finish()


if __name__ == "__main__":
    raise SystemExit(main())
