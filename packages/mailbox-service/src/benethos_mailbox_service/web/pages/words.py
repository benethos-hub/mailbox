"""The words the pages show for the values of the API (UI 4.7).

The API keeps its values as they are stored, such as ``needs_reauth``.
A page shows each through one table here, in its tags, the options of
its filters, their chips and its messages, never the stored value.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from ...data.models import ProviderType
from ...domain.accounts import connection_of, connections

ACCOUNT_STATUS = {
    "connected": "connected",
    "needs_reauth": "needs new credentials",
    "unreachable": "unreachable",
}
OUTBOX_STATE = {
    "queued": "queued",
    "sending": "sending",
    "copying": "copying to Sent",
    "sent": "sent",
    "failed": "failed",
    "unknown": "unknown",
    "cancelled": "cancelled",
}
SEND_OUTCOME = {
    "sending": "sending",
    "sent": "sent",
    "denied": "denied",
    "failed": "failed",
    "queued": "queued",
    "cancelled": "cancelled",
    "unknown": "unknown",
}
# Why a send failed or was denied, by the code it kept.
SEND_ERROR = {
    "bad_request": "not a valid message",
    "conflict": "in conflict with another change",
    "connect_error": "the server could not be reached",
    "credential_missing": "no credentials",
    "credential_unreadable": "the credentials cannot be read",
    "forbidden": "no right to send",
    "idempotency_conflict": "the same key with other content",
    "internal_error": "a failure in the service",
    "not_found": "the account or draft is gone",
    "not_supported": "the account cannot send",
    "provider_auth_failed": "the provider refused the sign-in",
    "provider_error": "the provider refused it",
    "provider_unavailable": "the provider could not be reached",
    "rate_limited": "too many requests",
    "recipient_not_allowed": "a recipient not allowed",
    "send_limit_reached": "the send limit was reached",
    "service_unavailable": "the service was not ready",
    "setup_required": "the service is not set up",
    "storage_error": "the storage failed",
    "unauthorized": "not signed in",
}
# What each event of a webhook tells its receiver.
WEBHOOK_EVENT = {
    "message.created": "a message arrived in a folder",
    "message.updated": "a message was read, starred or flagged",
    "message.deleted": "a message was deleted or left a folder",
    "message.sent": "a message was sent",
    "message.send_failed": "a send from the outbox failed",
    "message.send_unknown": "a send from the outbox may or may not have gone out",
    "message.send_cancelled": "a send waiting in the outbox was cancelled",
    "account.needs_reauth": "an account needs a new sign-in",
}
# What an account signs in with, by the name its credential is stored as.
CREDENTIAL = {
    "password": "password",
    "token": "API token",
    "refresh_token": "sign-in at the provider",
}
# Where a lookup of an address asks, and what came of it.
DISCOVERY_SOURCE = {
    "preset": "the list of known providers",
    "autoconfig": "the domain's own autoconfig",
    "jmap": "the domain's own JMAP record",
    "ispdb": "Thunderbird's database",
    "mx": "the domain's mail servers",
}
SOURCE_OUTCOME = {
    "found": "knows the address",
    "nothing": "knows nothing",
    "failed": "could not be asked",
}
WORDS: dict[str, Mapping[str, str]] = {
    "account_status": ACCOUNT_STATUS,
    "webhook_event": WEBHOOK_EVENT,
    "outbox_state": OUTBOX_STATE,
    "send_outcome": SEND_OUTCOME,
    "send_error": SEND_ERROR,
    "credential": CREDENTIAL,
    "discovery_source": DISCOVERY_SOURCE,
    "source_outcome": SOURCE_OUTCOME,
}


def word(kind: str, value: object) -> str:
    """The page's word for ``value`` of the table ``kind``. A value the
    table lacks reads with spaces for its underscores."""
    stored = str(getattr(value, "value", value))
    return WORDS[kind].get(stored) or stored.replace("_", " ")


def options(kind: str) -> list[tuple[str, str]]:
    """Every value of the table ``kind`` with its word, for a filter."""
    return list(WORDS[kind].items())


def provider_word(kind: ProviderType | str) -> str:
    """The name of a kind of account, such as IMAP or Gmail."""
    return connection_of(kind).name


def provider_options(present: Iterable[ProviderType]) -> list[tuple[str, str]]:
    """The kinds of account the installation offers, and any kind of the
    accounts ``present``, each with its name, for a filter."""
    offered = {c.kind for c in connections()} | {p.value for p in present}
    return [(p.value, provider_word(p)) for p in ProviderType if p.value in offered]


# What a group of rights gives, in plain words, beside its tick. Its
# operations stay its tooltip. ``audit`` means one thing on an account
# and another for the service.
RIGHTS_ON_AN_ACCOUNT = {
    "accounts.read": "see the account and how it syncs",
    "mail.read": "read mail, folders, threads and attachments",
    "mail.write": (
        "mark, flag and move mail, also to the trash, make and rename folders"
    ),
    "mail.delete": "delete mail for good and remove folders",
    "drafts": "write, change and delete drafts",
    "send": "send mail and see its outbox",
    "mail.share": "share an attachment by a link",
    "audit": "see what was sent",
    "accounts.manage": "change, check and remove the account",
}
RIGHTS_OF_THE_SERVICE = {
    "admin": "every right",
    "accounts.connect": "connect new accounts",
    "users.read": "see users, roles and tokens",
    "users.manage": "change users, roles, tokens and passwords",
    "webhooks.manage": "set up and change webhooks",
    "audit": "read the audit of administration",
    "metrics": "read the figures for a monitor",
    "settings.manage": "read and change the settings",
    "attach.own": "keep one's own addresses to fetch files from",
}


def right_word(name: str, service: bool = False) -> str:
    """What the group of rights ``name`` gives, in plain words."""
    table = RIGHTS_OF_THE_SERVICE if service else RIGHTS_ON_AN_ACCOUNT
    return table.get(name, "")
