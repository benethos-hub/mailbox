"""Sending: a message at once, or a stored draft, each with the
``Idempotency-Key`` the caller chose, read into ``Sent``. Put into the
outbox instead, sent in the background, each answers its job, an
``OutboxEntry``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..calls import Call, given, path
from ..models import OutboxEntry, Sent
from .outbox import entry


def send_message(
    account_id: str, message: dict[str, Any], idempotency_key: str
) -> Call[Sent]:
    """Sends at once. A message for the outbox, by its ``outbox`` or
    ``send_at``, is a ``ValueError``: its answer is no ``Sent`` but a job."""
    if message.get("outbox") or message.get("send_at") is not None:
        raise ValueError(
            "send_message sends at once: a message with outbox or send_at "
            "goes through queue_message"
        )
    return Call(
        "POST",
        path("accounts", account_id, "send"),
        _sent,
        json=given(message),
        headers=_keyed(idempotency_key),
    )


def send_draft(account_id: str, draft_id: str, idempotency_key: str) -> Call[Sent]:
    return Call(
        "POST",
        path("accounts", account_id, "drafts", draft_id, "send"),
        _sent,
        headers=_keyed(idempotency_key),
    )


def queue_message(
    account_id: str,
    message: dict[str, Any],
    idempotency_key: str,
    send_at: datetime | None = None,
) -> Call[OutboxEntry]:
    """``send_message`` through the outbox: kept as a draft and sent in the
    background, at ``send_at`` or at once. A provider away does not lose it."""
    return Call(
        "POST",
        path("accounts", account_id, "send"),
        entry,
        json=given({**message, **_queued(send_at)}),
        headers=_keyed(idempotency_key),
    )


def queue_draft(
    account_id: str,
    draft_id: str,
    idempotency_key: str,
    send_at: datetime | None = None,
) -> Call[OutboxEntry]:
    """``send_draft`` through the outbox, at ``send_at`` or at once. A
    draft changed or deleted before then is not sent."""
    return Call(
        "POST",
        path("accounts", account_id, "drafts", draft_id, "send"),
        entry,
        json=_queued(send_at),
        headers=_keyed(idempotency_key),
    )


def _keyed(idempotency_key: str) -> dict[str, str]:
    """The header of the key. One no header can carry is a wrong argument:
    httpx would refuse it as if the service were not there."""
    if not idempotency_key or not all("!" <= char <= "~" for char in idempotency_key):
        raise ValueError(
            "an idempotency key has at least one character, each of printable "
            "ASCII and no blank"
        )
    return {"Idempotency-Key": idempotency_key}


def _queued(send_at: datetime | None) -> dict[str, Any]:
    """The fields that put a send into the outbox."""
    found: dict[str, Any] = {"outbox": True}
    if send_at is not None:
        found["send_at"] = send_at.isoformat()
    return found


def _sent(found: dict[str, Any]) -> Sent:
    return Sent(
        message_id_header=str(found["message_id_header"]),
        refused=list(found.get("refused") or []),
        original_marked=found.get("original_marked"),
        sent_copy_id=found.get("sent_copy_id"),
    )
