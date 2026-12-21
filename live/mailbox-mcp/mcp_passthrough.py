"""Live check of the MCP server for callers with their own tokens.

    uv run python live/mailbox-mcp/mcp_passthrough.py

Starts a service of its own with a throwaway database, as mcp_http.py
does, adds the first two test accounts and makes a user that may only
read them. Then it starts ``benethos-mailbox-mcp passthrough``, the
pass-through program, on a free port, without a token of its own. It
connects with the user's API token as the bearer, lists the tools, calls
``list_accounts`` and ``server_status``, and checks that a token the
service does not know is refused. A second user, who may write drafts
in the first account, is allowed an address of a file server of the
check's own, set on the user's page by the administrator with the
password once more: a file from it lands in a draft, which is deleted, and a
URL outside it and a path are refused. Nothing is sent. Credentials,
URLs and mail content are never printed.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys

import anyio
import httpx
from common.accounts import accounts, read_env, register_all
from common.admin import made_user, ui_sign_in, user_token
from common.processes import free_port, program, started, stop
from common.run import Run
from common.service import throwaway_service
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from mcp_common.mcp_caller_attach import Files, allow, check_caller_attach, file_server
from mcp_common.mcp_session import READ_TOOLS
from mcp_common.mcp_status import check_status

from benethos_mailbox_client import SyncMailboxClient

# Settings that would give the server a token of its own: unset, or it
# refuses to start.
OWN_TOKENS = (
    "MAILBOX_SERVICE_TOKEN",
    "MAILBOX_SERVICE_TOKEN_FILE",
    "MAILBOX_MCP_BEARER_TOKEN",
    "MAILBOX_MCP_BEARER_TOKEN_FILE",
    "MAILBOX_MCP_ATTACH_DIRS",
    "MAILBOX_MCP_ATTACH_URLS",
)


def start_mcp(api_url: str, port: int) -> subprocess.Popen[bytes]:
    env = {
        **{k: v for k, v in os.environ.items() if k not in OWN_TOKENS},
        "MAILBOX_SERVICE_URL": api_url,
    }
    process = subprocess.Popen(
        [program("benethos-mailbox-mcp"), "passthrough", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    started(process, f"http://127.0.0.1:{port}/mcp", "the MCP server")
    return process


async def check_passthrough(
    run: Run, url: str, api_token: str, emails: set[str]
) -> None:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "live", "version": "0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream"}
    unknown = f"Bearer {secrets.token_urlsafe(32)}"
    async with httpx.AsyncClient() as plain:
        missing = await plain.post(url, json=body, headers=headers)
        wrong = await plain.post(
            url, json=body, headers={**headers, "Authorization": unknown}
        )
    run.check(
        "without a token and with one the service does not know: 401",
        missing.status_code == wrong.status_code == 401,
        f"{missing.status_code}, {wrong.status_code}",
    )
    client = create_mcp_http_client(headers={"Authorization": f"Bearer {api_token}"})
    async with (
        client,
        streamable_http_client(url, http_client=client) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        run.check(
            "with the user's token: the read tools of that user",
            tools == READ_TOOLS,
            ", ".join(sorted(tools)),
        )
        await check_status(run, session, api_token, "streamable-http")
        listed = await session.call_tool("list_accounts", {})
        found = (listed.structured_content or {}).get("result", [])
        run.check(
            "list_accounts as that user",
            {a["email"].lower() for a in found} == emails,
            f"{len(found)} accounts",
        )


async def check_files(
    run: Run,
    url: str,
    token: str,
    admin: SyncMailboxClient,
    account_id: str,
    files: Files,
) -> None:
    client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with (
        client,
        streamable_http_client(url, http_client=client) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        await check_caller_attach(run, session, admin, account_id, files)


def main() -> int:
    env = read_env()
    test_accounts = accounts(env)[:2]
    run = Run()
    mcp_port = free_port()
    with throwaway_service("mailbox-mcp-passthrough-") as service:
        with service.mailbox() as client:
            ids = register_all(run, client, env, test_accounts)
            if len(ids) != len(test_accounts):
                return 1
            token = user_token(client, ids, ["mail.read"])
            writer = made_user(client, ids[:1], ["mail.read", "drafts"])
        mcp = start_mcp(service.url, mcp_port)
        try:
            print("\n== the MCP server, each caller with its own token")
            anyio.run(
                check_passthrough,
                run,
                f"http://127.0.0.1:{mcp_port}/mcp",
                token,
                {a["email"].lower() for a in test_accounts},
            )
            print("\n== a file from the caller's own address")
            with (
                service.mailbox() as client,
                file_server() as files,
                httpx.Client(base_url=service.url, follow_redirects=True) as browser,
            ):
                ui_sign_in(
                    browser, service.admin_user.name, service.admin_user.password
                )
                allow(browser, writer.user_id, files, service.admin_user.password)
                anyio.run(
                    check_files,
                    run,
                    f"http://127.0.0.1:{mcp_port}/mcp",
                    writer.token,
                    client,
                    ids[0],
                    files,
                )
        finally:
            stop(mcp)
    return run.finish()


if __name__ == "__main__":
    sys.exit(main())
