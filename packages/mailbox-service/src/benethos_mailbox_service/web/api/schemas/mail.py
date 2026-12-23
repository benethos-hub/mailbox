"""What the mail routes take beyond the types of ``data.models``."""

from __future__ import annotations

from datetime import datetime
from typing import TypeVar

from pydantic import BaseModel, Field

from ....data.models import DraftMessage

M = TypeVar("M", bound=BaseModel)


def narrowed(kind: type[M], request: M) -> M:
    """``request`` as the ``kind`` it extends, without the fields it adds.
    It was validated as part of the request, so nothing is validated
    again and its attachments are shared, not copied."""
    return kind.model_construct(**{n: getattr(request, n) for n in kind.model_fields})


class DraftReplacement(DraftMessage):
    """A draft as `create_draft` takes it, and which attachments of the
    stored draft to keep."""

    keep_attachments: list[str] = Field(
        default_factory=list,
        description=(
            "Ids of attachments of the stored draft that go into the new one, "
            "before those `attachments` brings. Any other stored attachment "
            "is gone afterwards."
        ),
    )

    def draft(self) -> DraftMessage:
        """The draft alone, without what is kept of the stored one."""
        return narrowed(DraftMessage, self)


class LinkRequest(BaseModel):
    """How long a link to an attachment is to hold."""

    expires_in: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Seconds the link holds. Left out: as long as the service is set "
            "to, `MAILBOX_SERVICE_LINK_SECONDS`, 120 by default. More than "
            "that answers `400`."
        ),
    )


class AttachmentLink(BaseModel):
    """A link to an attachment: whoever holds the URL fetches the
    attachment once, without a token, until `expires_at`."""

    url: str = Field(
        description=(
            "Fetched with GET and no Authorization. Shown once: the service "
            "keeps only a digest of its secret."
        )
    )
    expires_at: datetime
    content_type: str
    size: int
    filename: str | None = None
