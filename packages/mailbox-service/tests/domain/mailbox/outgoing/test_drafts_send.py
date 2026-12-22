"""Drafts (CONCEPT 6.4): sending a draft."""

from __future__ import annotations

import asyncio
from email import message_from_bytes

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.mail import compose
from benethos_mailbox_service.data.models import (
    Grant,
)

from ....conftest import bearer_for, memory_of
from .drafts_helpers import drafts_url

# --- sending a draft ----------------------------------------------------------------


def test_a_sent_draft_goes_out_as_stored_and_is_gone(
    client: TestClient, services: Services, account_id: str
) -> None:
    draft = client.post(
        drafts_url(account_id),
        json={
            "to": [{"email": "bob@example.com"}],
            "bcc": [{"email": "carol@example.com"}],
            "subject": "Plan",
            "text": "Ready.",
        },
    ).json()
    sent = client.post(f"{drafts_url(account_id, draft['id'])}/send")
    assert sent.status_code == 200
    result = sent.json()
    assert result["sent_copy_id"]

    [(sender, recipients, raw)] = memory_of(services, account_id).outbox
    assert sender == "me@example.com"
    assert recipients == ["bob@example.com", "carol@example.com"]
    out = message_from_bytes(raw)
    assert out["Bcc"] is None and out[compose.REFERENCE_HEADER] is None
    assert out["Message-ID"] == result["message_id_header"]

    assert client.get(drafts_url(account_id)).json()["items"] == []
    again = client.post(f"{drafts_url(account_id, draft['id'])}/send")
    assert again.status_code == 404


# A draft another mail client left there.
HEAD = b"To: bob@example.com\r\nMIME-Version: 1.0\r\n"


@pytest.mark.parametrize("header", [b"Message-ID:\r\n", b"Message-ID: \r\n" * 2, b""])
def test_a_draft_without_an_id_of_its_own_gets_one(
    client: TestClient, services: Services, account_id: str, header: bytes
) -> None:
    memory = memory_of(services, account_id)
    for options in ({}, {"outbox": True}):
        draft = asyncio.run(memory.save_draft(HEAD + header + b"\r\nHello\r\n", None))
        sent = client.post(f"{drafts_url(account_id, draft.id)}/send", json=options)
        assert sent.status_code < 300, sent.text
    [(_, _, raw)] = memory.outbox
    out = message_from_bytes(raw)
    assert out.get_all("Message-ID") == [out["Message-ID"]]
    assert str(out["Message-ID"]).startswith("<")


def test_a_draft_that_cannot_be_written_anew_is_refused(
    client: TestClient, services: Services, account_id: str
) -> None:
    """Never a failure of the service."""
    raw = HEAD
    for level in range(1500):
        raw += b'Content-Type: multipart/mixed; boundary="b%d"\r\n\r\n--b%d\r\n' % (
            level,
            level,
        )
    memory = memory_of(services, account_id)
    draft = asyncio.run(memory.save_draft(raw, None))
    answer = client.post(f"{drafts_url(account_id, draft.id)}/send")
    assert (answer.status_code, memory.outbox) == (400, [])
    assert "cannot be sent as it is stored" in answer.text


def test_a_sent_reply_draft_marks_the_original(
    client: TestClient, account_id: str
) -> None:
    draft = client.post(
        drafts_url(account_id),
        json={"reference": {"message_id": "m1", "action": "reply"}, "text": "Gern."},
    ).json()
    assert client.post(f"{drafts_url(account_id, draft['id'])}/send").is_success
    original = client.get(f"/v1/accounts/{account_id}/messages/m1").json()
    assert "$answered" in original["keywords"]


def test_a_draft_marks_only_what_its_sender_may_change(
    app_client: TestClient, client: TestClient, services: Services, account_id: str
) -> None:
    """Any client that writes drafts may name an original in a draft."""
    url = f"/v1/accounts/{account_id}/messages/m1"
    reply = {"reference": {"message_id": "m1", "action": "reply"}, "text": "Gern."}

    def sent_by(*allow: str) -> bool:
        draft = client.post(drafts_url(account_id), json=reply).json()
        sender = bearer_for(services, Grant(accounts=[account_id], allow=list(allow)))
        answer = app_client.post(
            f"{drafts_url(account_id, draft['id'])}/send", headers=sender
        )
        assert answer.status_code == 200
        return bool(answer.json()["original_marked"])

    assert sent_by("send") is False
    assert "$answered" not in client.get(url).json()["keywords"]
    assert sent_by("send", "mail.write") is True
    assert "$answered" in client.get(url).json()["keywords"]


def test_a_draft_without_recipients_is_not_sent(
    client: TestClient, services: Services, account_id: str
) -> None:
    draft = client.post(drafts_url(account_id), json={"text": "x"}).json()
    answer = client.post(f"{drafts_url(account_id, draft['id'])}/send")
    assert answer.status_code == 400
    assert not memory_of(services, account_id).outbox


def test_sending_a_draft_is_the_right_to_send(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    drafter = bearer_for(services, Grant(accounts=[account_id], allow=["drafts"]))
    draft = app_client.post(
        drafts_url(account_id),
        json={"to": [{"email": "bob@example.com"}], "text": "x"},
        headers=drafter,
    ).json()
    url = f"{drafts_url(account_id, draft['id'])}/send"
    refused = app_client.post(url, headers=drafter)
    assert refused.status_code == 403
    assert "send_draft" in refused.json()["error"]["message"]

    sender = bearer_for(services, Grant(accounts=[account_id], allow=["send"]))
    assert app_client.post(url, headers=sender).status_code == 200


def test_a_retried_draft_send_goes_out_once(
    client: TestClient, services: Services, account_id: str
) -> None:
    draft = client.post(
        drafts_url(account_id), json={"to": [{"email": "bob@example.com"}]}
    ).json()
    url = f"{drafts_url(account_id, draft['id'])}/send"
    key = {"Idempotency-Key": "draft-once"}
    first = client.post(url, headers=key)
    second = client.post(url, headers=key)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert len(memory_of(services, account_id).outbox) == 1
