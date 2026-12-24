"""Mails a program made and chance changed, a few hundred of a fixed
seed: each one lists, opens, hands out its files and is answered, and a
draft of it goes out or is refused. What such a run found once stands as
a case of its own in ``test_decode``."""

from __future__ import annotations

import random
from contextlib import suppress
from datetime import UTC, datetime

import pytest

from benethos_mailbox_service.data.mail import compose, convert, outbound
from benethos_mailbox_service.data.mail.parse import ParsedMessage
from benethos_mailbox_service.data.models import Message
from benethos_mailbox_service.errors import BadRequestError

from .mutated_helpers import mutated


@pytest.mark.parametrize("seed", range(8))
def test_a_mail_chance_changed_is_read_and_answered(seed: int) -> None:
    chance = random.Random(seed)
    for _ in range(60):
        raw = mutated(chance)
        try:
            _used(raw)
        except Exception as exc:
            raise AssertionError(f"{type(exc).__name__} for {raw!r}") from exc


def _used(raw: bytes) -> None:
    """A refusal is an answer, any other failure is one of the service."""
    parsed = ParsedMessage(raw)
    fields = {**convert.summary_fields(parsed), **convert.message_fields(parsed)}
    message = Message(id="m", account_id="a", folders=[], keywords=[], **fields)
    assert message.model_dump_json()
    convert.stored_draft(raw)
    compose.references(raw)
    for each in message.attachments:
        with suppress(BadRequestError):
            assert convert.attachment_of(raw, each.id).data is not None
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    with suppress(BadRequestError):
        out = outbound.outgoing(raw, now, "<new@example.org>")
        assert out.message_id and out.raw
    with suppress(BadRequestError):
        outbound.without_attachments(raw)
