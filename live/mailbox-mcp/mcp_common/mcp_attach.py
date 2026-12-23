"""Files attached by their source through the MCP server: one found by
its bare name in the second of two temporary folders, one fetched from a
link the service hands out, each in a draft of the first test account,
read back through the REST API and deleted. A path outside the folders
is refused with the folders named. Nothing is sent, and neither a path
nor a URL is printed."""

from __future__ import annotations

import tempfile
from pathlib import Path

from common.run import Run
from mcp import ClientSession

from benethos_mailbox_client import SyncMailboxClient

from .mcp_links import MAX_BYTES, first_pdf
from .mcp_session import mcp_session, text_of

CONTENT = b"mailbox-service MCP check, a file by its path\n"


async def check_attach(
    run: Run, url: str, token: str, admin: SyncMailboxClient, account_id: str
) -> None:
    """``token`` may read, share and write drafts in ``account_id``. The
    server may read two temporary folders and fetch the service's
    links."""
    with (
        tempfile.TemporaryDirectory(prefix="mailbox-mcp-attach-") as first,
        tempfile.TemporaryDirectory(prefix="mailbox-mcp-attach-") as second,
    ):
        Path(second, "mcp-attach.txt").write_bytes(CONTENT)
        settings = {
            "MAILBOX_MCP_ATTACH_DIRS": f"{first},{second}",
            "MAILBOX_MCP_ATTACH_URLS": f"{url}/v1/links/",
        }
        async with mcp_session(url, token, settings=settings) as session:
            await _by_path(run, session, admin, account_id)
            await _outside(run, session, admin, account_id, (first, second))
            await _by_link(run, session, url, admin, account_id)


async def drafted(
    session: ClientSession, account_id: str, filename: str, source: str
) -> tuple[str | None, str]:
    """The id of a draft with the file at ``source``, and the error the
    tool answered instead."""
    created = await session.call_tool(
        "create_draft",
        {
            "account_id": account_id,
            "subject": "mailbox-service MCP attach check",
            "text": "a file by its source",
            "attachments": [{"filename": filename, "source": source}],
        },
    )
    if created.is_error:
        return None, text_of(created)
    return (created.structured_content or {}).get("id"), ""


def stored_file(
    admin: SyncMailboxClient, account_id: str, draft_id: str
) -> tuple[str, str, bytes]:
    """Name, type and bytes of the one file of the stored draft."""
    stored = admin.get_message(account_id, draft_id)
    if len(stored.attachments) != 1:
        return "", "", b""
    file = stored.attachments[0]
    data = admin.get_attachment(account_id, draft_id, file.id, max_bytes=MAX_BYTES)
    return file.filename or "", file.content_type, data.data


async def _by_path(
    run: Run, session: ClientSession, admin: SyncMailboxClient, account_id: str
) -> None:
    draft_id, error = await drafted(
        session, account_id, "mcp-attach.txt", "mcp-attach.txt"
    )
    try:
        stored = stored_file(admin, account_id, draft_id) if draft_id else None
        run.check(
            "create_draft attaches a file of the second folder by its bare name",
            stored == ("mcp-attach.txt", "text/plain", CONTENT),
            error or (f"{stored[1]}, {len(stored[2])} bytes" if stored else ""),
        )
    finally:
        if draft_id:
            admin.delete_draft(account_id, draft_id)


async def _outside(
    run: Run,
    session: ClientSession,
    admin: SyncMailboxClient,
    account_id: str,
    folders: tuple[str, str],
) -> None:
    before = await session.call_tool("list_drafts", {"account_id": account_id})
    draft_id, error = await drafted(
        session, account_id, "outside.txt", "../outside.txt"
    )
    after = await session.call_tool("list_drafts", {"account_id": account_id})
    drafts = [
        len((r.structured_content or {}).get("drafts", [])) for r in (before, after)
    ]
    run.check(
        "a path outside the folders is refused, no draft written, both named",
        draft_id is None
        and "outside the folders" in error
        and all(str(Path(folder).resolve()) in error for folder in folders)
        and "MAILBOX_MCP_ATTACH_DIRS" in error
        and drafts[0] == drafts[1],
    )
    if draft_id is not None:
        admin.delete_draft(account_id, draft_id)


async def _by_link(
    run: Run,
    session: ClientSession,
    url: str,
    admin: SyncMailboxClient,
    account_id: str,
) -> None:
    found = await first_pdf(session)
    if found is None:
        print("SKIP  no PDF attachment in the test accounts for a link")
        return
    owner, message_id, attachment_id = found
    shared = await session.call_tool(
        "share_attachment",
        {"account_id": owner, "message_id": message_id, "attachment_id": attachment_id},
    )
    link = next(
        (
            line[len("URL: ") :]
            for line in text_of(shared).splitlines()
            if line.startswith("URL: ")
        ),
        "",
    )
    if not link.startswith(f"{url}/v1/links/"):
        run.check("share_attachment answers a link of the service", False)
        return
    expected = admin.get_attachment(
        owner, message_id, attachment_id, max_bytes=MAX_BYTES
    ).data
    draft_id, error = await drafted(session, account_id, "mcp-attach.pdf", link)
    try:
        stored = stored_file(admin, account_id, draft_id) if draft_id else None
        run.check(
            "create_draft attaches a file fetched from a link of the service",
            stored == ("mcp-attach.pdf", "application/pdf", expected),
            error or (f"{len(stored[2])} bytes" if stored else ""),
        )
    finally:
        if draft_id:
            admin.delete_draft(account_id, draft_id)
    again, error = await drafted(session, account_id, "again.pdf", link)
    if again:
        admin.delete_draft(account_id, again)
    run.check(
        "the link holds once: a second fetch is refused with its status",
        again is None and "answered 404" in error,
    )
