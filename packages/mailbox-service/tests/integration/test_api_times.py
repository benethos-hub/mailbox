"""Every time the API returns is in UTC, on every kind of mailbox: each
GET of docs/mailbox-service/openapi.json whose ids a test can name is
asked, and every value of its answer that reads as a time ends in `Z`
or `+00:00`. A new route or field that returns a foreign offset fails
here. What a request may send, such as `send_at` or `after`, is not
held to it."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import create_app
from benethos_mailbox_service.config import Settings

from ..conformance_helpers import KINDS, box, mail, services_of
from ..conftest import admin_bearer

DOCUMENT = Path(__file__).parents[4] / "docs" / "mailbox-service" / "openapi.json"
# A date with a time of day, as the API writes one.
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def gets() -> list[str]:
    paths = json.loads(DOCUMENT.read_text(encoding="utf-8"))["paths"]
    return [path for path, operations in paths.items() if "get" in operations]


def times_in(value: Any, where: str = "") -> list[tuple[str, str]]:
    """Every string of ``value`` that reads as a time, with where it is."""
    if isinstance(value, dict):
        return [
            found
            for key, item in value.items()
            for found in times_in(item, f"{where}.{key}")
        ]
    if isinstance(value, list):
        return [
            found
            for index, item in enumerate(value)
            for found in times_in(item, f"{where}[{index}]")
        ]
    if isinstance(value, str) and TIME.fullmatch(value):
        return [(where, value)]
    return []


@pytest.mark.parametrize("kind", KINDS)
def test_every_time_the_api_returns_is_in_utc(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = box(kind)
    services, account_id = services_of(found, monkeypatch)
    client = TestClient(
        create_app(Settings(storage="memory"), services), headers=admin_bearer(services)
    )
    found.put(mail("Zoned", date="Tue, 01 Sep 2026 10:00:00 +0200"))
    listed = client.get(f"/v1/accounts/{account_id}/messages").json()["items"]
    [message] = [m for m in listed if m["subject"] == "Zoned"]
    ids = {
        "account_id": account_id,
        "message_id": message["id"],
        "user_id": client.get("/v1/me").json()["user_id"],
    }
    if message.get("thread_id"):
        ids["thread_id"] = message["thread_id"]
    asked: list[str] = []
    seen: list[tuple[str, str]] = []
    for path in gets():
        names = PLACEHOLDER.findall(path)
        if any(name not in ids for name in names):
            continue
        answer = client.get(path.format(**ids))
        if not answer.headers.get("content-type", "").startswith("application/json"):
            continue
        asked.append(path)
        seen += [(f"{path}{where}", value) for where, value in times_in(answer.json())]
    foreign = [
        (where, value)
        for where, value in seen
        if not (value.endswith("Z") or value.endswith("+00:00"))
    ]
    assert foreign == []
    # The mail's own times were among them.
    assert "/v1/accounts/{account_id}/messages/{message_id}" in asked
    assert any(value == "2026-09-01T08:00:00Z" for _, value in seen)
