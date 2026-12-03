"""What the user of an agent may do to send from one account, as the
mailbox service names it: its rights, each grant that allows sending, and
what the account can do. Read before a forward is sent."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["DRAFTS", "KEYWORDS", "SENDER_CHECK", "SendGrant", "SendRights"]

# The capabilities of an account a send needs, as the service names them:
# drafts kept, keywords kept, and a sender check of what comes in.
DRAFTS = "drafts"
KEYWORDS = "keywords"
SENDER_CHECK = "sender_check"


@dataclass(frozen=True, slots=True)
class SendGrant:
    """One grant that allows sending: the recipients it allows, None for
    anyone, and how many sends a day, None for no limit."""

    recipients: tuple[str, ...] | None
    max_per_day: int | None


@dataclass(frozen=True, slots=True)
class SendRights:
    """The rights of the user on an account, the grants that allow sending
    from it, and its capabilities, None when the service does not name
    them. An account the user is not granted has none of them."""

    account_id: str
    operations: frozenset[str]
    grants: tuple[SendGrant, ...]
    capabilities: frozenset[str] | None
