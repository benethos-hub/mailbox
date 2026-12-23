"""A request to send or to replace a draft, and what the domain gets of it:
the message alone, its attachments shared and not copied."""

from __future__ import annotations

from typing import Any

import pytest

from benethos_mailbox_service.data.models import OutgoingMessage
from benethos_mailbox_service.web.api.schemas import SendRequest

FULL: dict[str, Any] = {
    "to": [{"email": "bob@example.com", "name": "Bob"}],
    "cc": [{"email": "carol@example.com"}],
    "subject": "Plan",
    "text": "Hi.",
    "html": "<p>Hi.</p>",
    "reference": {"message_id": "m1", "action": "forward"},
    "attachments": [
        {"filename": "a.txt", "content_type": "text/plain", "data": "YQ=="}
    ],
    "attachments_from": [{"message_id": "m2", "attachment_id": "att_0"}],
}


@pytest.mark.parametrize("fields", [FULL, {"to": [{"email": "bob@example.com"}]}])
def test_the_message_of_a_request_is_the_message_alone(fields: dict[str, Any]) -> None:
    request = SendRequest.model_validate(
        {**fields, "outbox": True, "send_at": "2026-12-24T10:00:00Z"}
    )
    message = request.message()
    assert type(message) is OutgoingMessage
    # An Idempotency-Key compares what is dumped: not a byte may differ.
    plain = OutgoingMessage.model_validate(fields)
    assert message == plain
    assert message.model_dump_json() == plain.model_dump_json()
    for ours, sent in zip(message.attachments, request.attachments, strict=True):
        assert ours.data is sent.data
