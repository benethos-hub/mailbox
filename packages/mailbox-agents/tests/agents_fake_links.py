"""The one-time links of the fake mailbox service: a link to an
attachment of a message it holds, as ``share_attachment`` answers it."""

from __future__ import annotations

from typing import Any

import httpx

# The lifetime the service gives a link when none is asked for.
EXPIRES_AT = "2026-11-17T08:02:00+00:00"


def made(
    messages: dict[tuple[str, str], dict[str, Any]],
    parts: list[str],
    shared: list[str],
) -> httpx.Response:
    """A link to the attachment the path names, kept in ``shared`` by its
    id, or 404 for a message or an attachment the service does not hold."""
    account, message, attachment = parts[1], parts[3], parts[5]
    found = messages.get((account, message))
    listed = {a["id"]: a for a in (found or {}).get("attachments", [])}
    if attachment not in listed:
        body = {"error": {"code": "not_found", "message": "no such attachment"}}
        return httpx.Response(404, json=body)
    shared.append(attachment)
    item = listed[attachment]
    return httpx.Response(
        200,
        json={
            "url": f"https://mail.example.test/v1/shared/{message}-{attachment}",
            "expires_at": EXPIRES_AT,
            "content_type": item["content_type"],
            "size": item["size"],
            "filename": item.get("filename"),
        },
    )
