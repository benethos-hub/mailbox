"""A message written as HTML alone, of which no text can be made: the
caller's own body, so the request is refused and says what helps."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_common.mail import plaintext
from benethos_mailbox_service.assembly import Services

from ....conftest import memory_of

HTML = "<p>words of the caller</p>"
REPLY = {"reference": {"message_id": "m0", "action": "reply"}}


@pytest.fixture(autouse=True)
def unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    def raises(html: str) -> str:
        raise plaintext.UnreadableError("no text can be made of the HTML (IndexError)")

    monkeypatch.setattr(plaintext, "from_html", raises)


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("send", {}),
        ("drafts", {}),
        ("send", {"outbox": True}),
        ("send", REPLY),
        ("drafts", REPLY),
    ],
    ids=["send", "draft", "outbox", "reply", "reply draft"],
)
def test_it_is_refused_and_goes_with_a_text_beside_it(
    client: TestClient,
    services: Services,
    account_id: str,
    path: str,
    fields: dict[str, Any],
) -> None:
    body = {"to": [{"email": "you@example.com"}], "html": HTML, **fields}
    url = f"/v1/accounts/{account_id}/{path}"
    held = len(memory_of(services, account_id).messages)
    refused = client.post(url, json=body)
    assert refused.status_code == 400, refused.text
    error = refused.json()["error"]
    assert error["code"] == "bad_request" and "html" in error["message"]
    assert "text" in error["message"] and "words" not in error["message"]
    assert len(memory_of(services, account_id).messages) == held
    assert client.post(url, json={**body, "text": "Hi"}).is_success
