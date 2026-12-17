"""The audit of sends: each attempt to send, and how it came out."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class SendRecord:
    """One attempt to send from an account. ``operation`` is
    ``send_message`` or ``send_draft``, ``outcome`` ``sent``, ``denied`` or
    ``failed`` with its ``error``, ``sending`` while the mail server has
    not answered, or ``unknown`` when it may have gone out, ``refused``
    the recipients the server did not take. A send through the outbox
    adds ``queued`` and ``cancelled``, and ``outbox_job_id`` names its
    job."""

    id: str
    created_at: datetime
    user_id: str
    credential_id: str | None
    account_id: str
    operation: str
    recipients: tuple[str, ...]
    outcome: str
    error: str | None
    refused: tuple[str, ...]
    message_id_header: str | None
    outbox_job_id: str | None = None
