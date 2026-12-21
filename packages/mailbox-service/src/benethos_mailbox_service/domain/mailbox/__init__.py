"""Mail: folders and messages of one account and across accounts,
sending and drafts, the grant limits on sending and its audit, links to
attachments.

``MailboxService`` is the facade. Sending is ``MailboxService.outgoing``,
links to attachments ``AttachmentLinks``.
"""

from __future__ import annotations

from .folders import find_folder
from .links import (
    LINK_GONE,
    LINK_SECONDS,
    SECRET_LENGTH,
    AttachmentLinks,
    SharedLink,
)
from .outgoing import Answer, Idempotency, OutboxRunner, SendControl, answer_of
from .service import MailboxService

__all__ = [
    "Answer",
    "answer_of",
    "LINK_GONE",
    "LINK_SECONDS",
    "SECRET_LENGTH",
    "AttachmentLinks",
    "OutboxRunner",
    "Idempotency",
    "MailboxService",
    "SendControl",
    "SharedLink",
    "find_folder",
]
