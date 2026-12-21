"""Files a caller of ``passthrough`` or ``oauth`` attaches by a URL.

A small file server of the check's own on 127.0.0.1 holds one text file
under two paths. An administrator names the first as the caller's own
address on the user's page of the service, with the password once more,
the second lies outside it. A draft of the first test account
takes the file from the first, read back through the REST API and
deleted. The second is refused before anything is fetched, naming the
caller's address and who adds one, and so is a path. Nothing is sent,
and no URL is printed."""

from __future__ import annotations

import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
from common.admin import csrf_of
from common.connected_service import next_code
from common.run import Run
from mcp import ClientSession

from benethos_mailbox_client import SyncMailboxClient

from .mcp_attach import drafted, stored_file

CONTENT = b"mailbox-service MCP check, a file of a caller's own address\n"
NAME = "mcp-attach.txt"


class Files:
    """The check's file server: its address and the paths it was asked
    for."""

    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.asked: list[str] = []

    @property
    def address(self) -> str:
        """The address the service allows the caller."""
        return f"{self.base}/inside/"

    def url(self, folder: str) -> str:
        return f"{self.base}/{folder}/{NAME}"


@contextmanager
def file_server() -> Iterator[Files]:
    """The file server, running until the block ends."""
    holder: list[Files] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            holder[0].asked.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(CONTENT)))
            self.end_headers()
            self.wfile.write(CONTENT)

        def log_message(self, *_: Any) -> None:
            """No line per request."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    holder.append(Files(server.server_address[1]))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield holder[0]
    finally:
        server.shutdown()
        server.server_close()


def allow(
    browser: httpx.Client,
    user_id: str,
    files: Files,
    password: str,
    secret: bytes | None = None,
) -> None:
    """The file server's first path as the user's own address, set on the
    user's page by an administrator signed in to ``browser``, as a person
    does it: with the password once more, and a code where the
    administrator has a second factor of ``secret``."""
    form = {"attach_urls": files.address, "password": password}
    if secret is not None:
        form["code"] = next_code(secret)
    page = browser.get(f"/ui/users/{user_id}")
    answer = browser.post(
        f"/ui/users/{user_id}/attach-urls",
        data={"csrf_token": csrf_of(page.text), **form},
    )
    if "Addresses saved. 1 kept." not in answer.text:
        sys.exit("the user's address to fetch a file from was not saved")


async def _drafts(session: ClientSession, account_id: str) -> int:
    listed = await session.call_tool("list_drafts", {"account_id": account_id})
    return len((listed.structured_content or {}).get("drafts", []))


async def check_caller_attach(
    run: Run,
    session: ClientSession,
    admin: SyncMailboxClient,
    account_id: str,
    files: Files,
) -> None:
    """``session`` is a caller allowed the file server's first path, who
    may read and write drafts in ``account_id``."""
    draft_id, error = await drafted(session, account_id, NAME, files.url("inside"))
    try:
        stored = stored_file(admin, account_id, draft_id) if draft_id else None
        run.check(
            "create_draft attaches a file from the caller's own address",
            stored == (NAME, "text/plain", CONTENT),
            error or (f"{len(stored[2])} bytes" if stored else ""),
        )
    finally:
        if draft_id:
            admin.delete_draft(account_id, draft_id)
    before = await _drafts(session, account_id)
    draft_id, error = await drafted(session, account_id, NAME, files.url("outside"))
    if draft_id:
        admin.delete_draft(account_id, draft_id)
    run.check(
        "a URL outside it is refused, nothing fetched, no draft written",
        draft_id is None
        and files.address in error
        and "An administrator of the mail service adds another one" in error
        and "MAILBOX_MCP" not in error
        and not any(path.startswith("/outside/") for path in files.asked)
        and await _drafts(session, account_id) == before,
    )
    draft_id, error = await drafted(session, account_id, NAME, NAME)
    if draft_id:
        admin.delete_draft(account_id, draft_id)
    run.check(
        "a path is refused, the server reads no file from its disk",
        draft_id is None and "reads no file from its disk" in error,
    )
