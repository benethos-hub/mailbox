"""What the page Settings says of a change (docs/mailbox-service/ui/pages.md
4.2): what it ends, or when it applies, a sentence for each setting that
changes there. A test holds the names to the settings that do."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from ...domain.settings import Change

NEXT_REQUEST = "It applies from the next request."
_KEEPS_ITS_END = f"What was given an end before keeps it. {NEXT_REQUEST}"
_ENDS_SESSIONS = "A shorter time ends older sessions at their next request."
_REMOVES = (
    "A shorter time removes the older records within the hour, which cannot be undone."
)
_NO_LIMIT = f"0 switches the limit off. {NEXT_REQUEST}"
_RETRY = (
    "A retry planned already keeps its time. It applies from the next failure of a "
    "post."
)
_NEXT_TO_A_SERVER = (
    "It applies from the next request to a server. An account's own limit wins."
)
_NEXT_FAILURE = (
    "It applies from the next failure. A server resting already keeps its end."
)

# The sentence of each setting changed by a value on the page.
AFTER = {
    "attach_urls": NEXT_REQUEST,
    "audit_days": f"{_REMOVES} 0 keeps every record.",
    "changes_days": _REMOVES,
    "connect_loopback": NEXT_REQUEST,
    "connect_redirect_hosts": NEXT_REQUEST,
    "connect_resources": NEXT_REQUEST,
    "connect_second_factor": NEXT_REQUEST,
    "discovery_ispdb": "It applies from the next lookup.",
    "discovery_per_minute": NEXT_REQUEST,
    "imap_attempts": _NEXT_FAILURE,
    "imap_burst": _NEXT_TO_A_SERVER,
    "imap_first_pause": _NEXT_FAILURE,
    "imap_longest_pause": _NEXT_FAILURE,
    "imap_requests_per_minute": _NEXT_TO_A_SERVER,
    "link_seconds": _KEEPS_ITS_END,
    "log_level": "It applies at once, to every line written after it.",
    "outbox_retry_hours": (
        "A job waiting already keeps its end. It applies to the next job put in the "
        "outbox."
    ),
    "providers": "It applies from the next connection.",
    "rate_limit_anonymous_per_minute": _NO_LIMIT,
    "rate_limit_per_minute": _NO_LIMIT,
    "session_idle_hours": _ENDS_SESSIONS,
    "session_max_hours": _ENDS_SESSIONS,
    "sessions_per_user": (
        "It applies at a user's next sign-in, which ends the oldest sessions until "
        "the number fits."
    ),
    "shown_once_minutes": _KEEPS_ITS_END,
    "sign_in_failures": NEXT_REQUEST,
    "sign_in_lockout_minutes": _KEEPS_ITS_END,
    "sign_in_name_wait": _KEEPS_ITS_END,
    "sync_idle": "The next round starts the watchers.",
    "sync_interval": (
        "0 switches the syncing off, a number on again. It applies from the next round."
    ),
    "thread_messages": NEXT_REQUEST,
    "thread_references": NEXT_REQUEST,
    "webhook_attempts": _RETRY,
    "webhook_first_retry": _RETRY,
    "webhook_longest_retry": _RETRY,
    "webhook_timeout": (
        "A post under way keeps its time. It applies from the next post."
    ),
}

# The sentence of a switch turned on or off, and of a list that lost an
# entry, where it says more than the one above.
ON = {
    "connect_second_factor": (
        "Users without a second factor are refused with their connected apps from "
        "the next request."
    ),
}
OFF = {
    "sync_idle": (
        "The watchers end within seconds at the next round, the accounts are polled "
        "then."
    ),
}
LOST = {
    "connect_resources": "Tokens for it are refused from the next request.",
    "providers": (
        "Accounts connected before keep working. A new connection of a kind no longer "
        "ticked is refused from the next request. With none ticked, every kind can be "
        "connected."
    ),
}
# The days records are kept, named before the sentence.
_DAYS = frozenset({"audit_days", "changes_days"})

# The lists whose entries are addresses or hosts, typed with the keyboard
# of an address.
ADDRESSES = frozenset({"attach_urls", "connect_redirect_hosts", "connect_resources"})


def after(name: str) -> str:
    """What a change of setting ``name`` to any value means."""
    return AFTER[name]


def after_change(change: Change) -> str:
    """What this change ends, or when it applies."""
    name, now = change.name, change.after
    if now is True and name in ON:
        return ON[name]
    if now is False and name in OFF:
        return OFF[name]
    if name in LOST and _lost(change.before, now):
        return LOST[name]
    if name in _DAYS:
        kept = f"Now {value_words(now)} days." if now else "Now every record is kept."
        return f"{kept} {AFTER[name]}"
    return AFTER[name]


def _lost(before: Collection[str] | None, now: Collection[str] | None) -> bool:
    """Whether a list lost an entry."""
    return any(entry not in (now or ()) for entry in before or ())


def value_words(value: Any) -> str:
    """The value of a setting in words: a whole number without ".0"."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, str | int | float):
        return str(value)
    return ", ".join(str(entry) for entry in value) or "none"
