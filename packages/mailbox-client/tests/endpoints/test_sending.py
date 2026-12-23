"""Sending a message and a draft, each with its Idempotency-Key, the same
for both clients."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from benethos_mailbox_client import Sent

from .api_fake import BODY, SENT, FakeApi


async def test_send_message(make_client: Callable) -> None:
    api = FakeApi(SENT)
    found = await make_client(api).send_message("acc_1", BODY, "key-1")
    assert api.call() == ("POST", "/v1/accounts/acc_1/send", {}, BODY)
    assert api.seen[0].headers["idempotency-key"] == "key-1"
    assert found == Sent("<m@x>", ["b@x.example"], original_marked=True)


@pytest.mark.parametrize(
    "queued", [{"outbox": True}, {"send_at": "2027-01-01T00:00:00+00:00"}]
)
async def test_a_message_for_the_outbox_is_not_sent_at_once(
    make_client: Callable, queued: dict[str, Any]
) -> None:
    """Its answer is a job that waits, which read as sent."""
    api = FakeApi(SENT)
    with pytest.raises(ValueError, match="goes through queue_message"):
        await make_client(api).send_message("acc_1", {**BODY, **queued}, "key-1")
    assert api.seen == []


async def test_a_message_that_leaves_the_outbox_out_is_sent(
    make_client: Callable,
) -> None:
    api = FakeApi(SENT)
    direct = {**BODY, "outbox": False, "send_at": None}
    await make_client(api).send_message("acc_1", direct, "key-1")
    assert len(api.seen) == 1


async def test_send_draft(make_client: Callable) -> None:
    api = FakeApi({**SENT, "sent_copy_id": "msg_9", "original_marked": None})
    found = await make_client(api).send_draft("acc_1", "drf_1", "key-2")
    path = "/v1/accounts/acc_1/drafts/drf_1/send"
    assert api.call() == ("POST", path, {}, None)
    assert api.seen[0].headers["idempotency-key"] == "key-2"
    assert found == Sent("<m@x>", ["b@x.example"], sent_copy_id="msg_9")


@pytest.mark.parametrize("key", ["", "a\nb", "schl\u00fcssel", "a b"])
async def test_a_key_no_header_carries_is_refused(
    make_client: Callable, key: str
) -> None:
    api = FakeApi(SENT)
    client = make_client(api)
    for name, sent in (
        ("send_message", BODY),
        ("queue_message", BODY),
        ("send_draft", "drf_1"),
        ("queue_draft", "drf_1"),
    ):
        with pytest.raises(ValueError, match="an idempotency key has"):
            await getattr(client, name)("acc_1", sent, key)
    assert api.seen == []
