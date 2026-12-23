"""An empty cursor is no cursor: every list refuses it alike, so a client
that lost its cursor hears of it instead of reading the first page again."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from ...source_helpers import REPOSITORY

# The list of connected apps answers 404 while no app may connect.
CONNECTIONS = "/v1/users/{user_id}/connections"


def _lists() -> list[str]:
    """The paths of the document that take a cursor."""
    document = REPOSITORY / "docs/mailbox-service/openapi.json"
    paths = json.loads(document.read_text(encoding="utf-8"))["paths"]
    return sorted(
        path
        for path, item in paths.items()
        for each in item.get("get", {}).get("parameters", [])
        if each["name"] == "cursor" and path != CONNECTIONS
    )


@pytest.mark.parametrize("path", _lists())
def test_an_empty_cursor_is_refused(
    client: TestClient, account_id: str, path: str
) -> None:
    [user, *_] = client.get("/v1/users").json()["items"]
    url = path.format(account_id=account_id, user_id=user["id"])
    answer = client.get(url, params={"cursor": "", "folder": "inbox"})
    assert answer.status_code == 400, answer.text
    assert answer.json()["error"]["message"] == "invalid cursor"
