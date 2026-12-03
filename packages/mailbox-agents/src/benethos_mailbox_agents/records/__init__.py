"""The models passed between the layers. Data only, no behaviour beyond
what reads a field."""

from __future__ import annotations

from .classified import Classified, NotClassified, NotClassifiedReason
from .decisions import LABEL, Decision, Evidence, Step, StepResult
from .items import KEYWORD_REMOVED, MESSAGE_DISCARDED, MESSAGE_GONE, OpenItem
from .mail import (
    DISCARD_ROLES,
    EVENTS,
    OWN_ROLES,
    Address,
    Attachment,
    Event,
    EventType,
    FolderRef,
    Headline,
    MailMessage,
    MessageRef,
    SharedFile,
    Thread,
)
from .profile import Profile
from .sending import DRAFTS, KEYWORDS, SENDER_CHECK, SendGrant, SendRights

__all__ = [
    "DISCARD_ROLES",
    "DRAFTS",
    "EVENTS",
    "KEYWORDS",
    "KEYWORD_REMOVED",
    "LABEL",
    "MESSAGE_DISCARDED",
    "MESSAGE_GONE",
    "OWN_ROLES",
    "SENDER_CHECK",
    "Address",
    "Attachment",
    "Classified",
    "Decision",
    "Event",
    "EventType",
    "Evidence",
    "FolderRef",
    "Headline",
    "MailMessage",
    "MessageRef",
    "NotClassified",
    "NotClassifiedReason",
    "OpenItem",
    "Profile",
    "SendGrant",
    "SendRights",
    "SharedFile",
    "Step",
    "StepResult",
    "Thread",
]
