"""The register of settings (docs/mailbox-service/concept/settings.md):
every field of ``Settings`` in one place, an entry of a group or
``AT_START``. Each entry says whether it is shown, whether it changes
while the service runs and whether a change asks for the password once
more, or is read at the start alone. A group has a title and a
description.

Type, default and bounds come from the fields of ``Settings``, never
written again here. A test holds every field of ``Settings`` to one place.
"""

from __future__ import annotations

import types
from dataclasses import dataclass
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import SecretStr

from ...config import Settings


@dataclass(frozen=True, slots=True)
class Entry:
    """One setting of a group: the field of ``Settings`` it shows, a label
    in words and a line of help. A secret names the field of its file as
    well, and shows whether either is set. ``adds``: what applies is the
    entries the configuration names and then those stored, never fewer
    than the configuration names. ``changeable``: it comes from the
    database once that is the source, and changes while the service
    runs. ``confirm``: a change of it asks for the password once more
    and, where the user has one, the second factor. ``shown``: it is on
    the page, in the answer of the API and in ``settings list``.
    ``at_start``: it is read at the start alone and shown, not
    changeable. ``step``: the settings of one step change together, held
    to their checks as a whole. Whether a setting is a secret follows
    from its type."""

    name: str
    label: str
    help: str
    secret_file: str | None = None
    adds: bool = False
    changeable: bool = False
    confirm: bool = True
    shown: bool = True
    at_start: bool = False
    step: str | None = None


@dataclass(frozen=True, slots=True)
class Group:
    """Settings that belong together: a title and a description of a
    sentence for the page."""

    name: str
    title: str
    description: str
    entries: tuple[Entry, ...]


GROUPS: tuple[Group, ...] = (
    Group(
        "sign_in",
        "Sign-in and sessions",
        (
            "How long a session of the UI lives and when failed sign-ins lock "
            "an address out."
        ),
        (
            Entry(
                "session_idle_hours",
                "Hours a session lives without a request",
                "A session of the UI ends after so long unused. A shorter time "
                "ends older sessions at their next request.",
                changeable=True,
            ),
            Entry(
                "session_max_hours",
                "Hours a session lives at most",
                "Used or not, a session of the UI ends after so long. A shorter "
                "time ends older sessions at their next request.",
                changeable=True,
            ),
            Entry(
                "sessions_per_user",
                "Sessions of one user",
                "At most. A new one ends the oldest. A change applies at a "
                "user's next sign-in.",
                changeable=True,
            ),
            Entry(
                "shown_once_minutes",
                "Minutes a secret shown once waits",
                "For the page that shows it. A secret shown before keeps its time.",
                changeable=True,
            ),
            Entry(
                "sign_in_failures",
                "Failed sign-ins before a lockout",
                "From one client address within the lockout time. Wrong "
                "API tokens and wrong UI passwords count alike.",
                changeable=True,
            ),
            Entry(
                "sign_in_lockout_minutes",
                "Minutes of a lockout",
                "How long an address that failed too often waits. An address "
                "locked before keeps its end.",
                changeable=True,
            ),
            Entry(
                "sign_in_name_wait",
                "Seconds a user name waits",
                "After as many failures with that name from anywhere. A name that "
                "waits already keeps its end.",
                changeable=True,
            ),
        ),
    ),
    Group(
        "requests",
        "Request limits",
        "How many requests a caller may make in a minute.",
        (
            Entry(
                "rate_limit_per_minute",
                "Requests a minute",
                "Per API token or UI session. A burst of half as many passes "
                "at once. 0 switches the limit off.",
                changeable=True,
            ),
            Entry(
                "rate_limit_anonymous_per_minute",
                "Requests a minute without a credential",
                "Per client address. 0 switches the limit off.",
                changeable=True,
            ),
            Entry(
                "discovery_per_minute",
                "Lookups of autodiscovery a minute",
                "Per user. A change applies to the next lookup.",
                changeable=True,
            ),
        ),
    ),
    Group(
        "mail",
        "Reading and sharing mail",
        "How long a link to an attachment holds and how large a thread is read.",
        (
            Entry(
                "link_seconds",
                "Seconds a link to an attachment holds",
                "At most: share_attachment may ask for fewer. A link shared before "
                "keeps its end.",
                changeable=True,
            ),
            Entry(
                "thread_messages",
                "Messages of a thread",
                "At most, the newest. A change applies to the next thread read.",
                changeable=True,
            ),
            Entry(
                "thread_references",
                "References kept to find a thread",
                "Of a message's References, the last ones, for the threads "
                "the service keeps itself (IMAP).",
                changeable=True,
            ),
        ),
    ),
    Group(
        "retention",
        "Retention",
        "How long the service keeps its records.",
        (
            Entry(
                "changes_days",
                "Days a change is kept",
                "A client that asks from an older point starts again from "
                "the current state.",
                changeable=True,
            ),
            Entry(
                "audit_days",
                "Days an audit record is kept",
                "Of sends and of administration. 0 keeps every record.",
                changeable=True,
            ),
        ),
    ),
    Group(
        "delivery",
        "Sending and webhooks",
        (
            "How long and how often the service tries to send a mail or to "
            "post to a webhook."
        ),
        (
            Entry(
                "outbox_retry_hours",
                "Hours the outbox tries a send",
                "After a job is due. Then it fails, and its draft stays.",
                changeable=True,
            ),
            Entry(
                "webhook_attempts",
                "Attempts at a webhook post",
                "Before its events are dropped.",
                changeable=True,
            ),
            Entry(
                "webhook_first_retry",
                "Seconds before the first retry of a post",
                "Doubled after each further failure.",
                changeable=True,
            ),
            Entry(
                "webhook_longest_retry",
                "Seconds between retries at most",
                "Not shorter than the first.",
                changeable=True,
            ),
            Entry(
                "webhook_timeout",
                "Seconds a receiver may take",
                "For one post.",
                changeable=True,
            ),
        ),
    ),
    Group(
        "sync",
        "Sync with the mail servers",
        "How often the service asks the mail servers, and how gently.",
        (
            Entry(
                "sync_interval",
                "Seconds between two polls",
                "Of every folder by the sync worker. 0 switches the syncing "
                "off. Applies from the next round.",
                changeable=True,
            ),
            Entry(
                "sync_idle",
                "Wait for a server to report a change",
                "Over IMAP IDLE or a JMAP server's event source. Applies "
                "from the next round.",
                changeable=True,
            ),
            Entry(
                "imap_requests_per_minute",
                "Requests a minute to an IMAP server",
                "Per account. An account's own limit wins.",
                changeable=True,
            ),
            Entry(
                "imap_burst",
                "Requests to an IMAP server at once",
                "Per account.",
                changeable=True,
            ),
            Entry(
                "imap_attempts",
                "Attempts at an IMAP server",
                "That does not answer, within one request.",
                changeable=True,
            ),
            Entry(
                "imap_first_pause",
                "Seconds an IMAP server rests first",
                "After the last attempt, doubled after each further failure.",
                changeable=True,
            ),
            Entry(
                "imap_longest_pause",
                "Seconds an IMAP server rests at most",
                "Not shorter than the first.",
                changeable=True,
            ),
        ),
    ),
    Group(
        "accounts",
        "Connecting accounts",
        (
            "Which kinds of account can be connected, and with which app at "
            "Microsoft and Google."
        ),
        (
            Entry(
                "providers",
                "Kinds of account that can be connected",
                "None named: every kind. Accounts connected before keep working.",
                changeable=True,
            ),
            Entry(
                "discovery_ispdb",
                "Ask Thunderbird's ISPDB",
                "In autodiscovery. It tells Mozilla the domain being set up.",
                changeable=True,
            ),
            Entry(
                "oauth_microsoft_client_id",
                "Microsoft: client id",
                "An app of the operator. None: the project's app.",
                changeable=True,
                step="microsoft",
            ),
            Entry(
                "oauth_microsoft_client_secret",
                "Microsoft: client secret",
                "Only for an app of the operator that has one.",
                secret_file="oauth_microsoft_client_secret_file",
                changeable=True,
                step="microsoft",
            ),
            Entry(
                "oauth_microsoft_tenant",
                "Microsoft: who may sign in",
                "common, consumers, organizations, or one tenant.",
                changeable=True,
                step="microsoft",
            ),
            Entry(
                "oauth_google_client_id",
                "Google: client id",
                "A client of the operator. None: Gmail over IMAP.",
                changeable=True,
                step="google",
            ),
            Entry(
                "oauth_google_client_secret",
                "Google: client secret",
                "Of that client.",
                secret_file="oauth_google_client_secret_file",
                changeable=True,
                step="google",
            ),
        ),
    ),
    Group(
        "connect",
        "Connected apps",
        (
            "Which apps may sign in for a user, and which MCP servers the "
            "service takes tokens from."
        ),
        (
            Entry(
                "connect_redirect_hosts",
                "Hosts a sign-in may go back to",
                "Over https.",
                changeable=True,
            ),
            Entry(
                "connect_loopback",
                "Back to this computer over http",
                "As a program on a person's own computer goes back.",
                changeable=True,
            ),
            Entry(
                "connect_second_factor",
                "A second factor for a connection",
                "Whether a user needs one to connect an app.",
                changeable=True,
            ),
            Entry(
                "connect_resources",
                "MCP servers whose tokens are taken",
                "Their public https addresses.",
                adds=True,
                changeable=True,
            ),
        ),
    ),
    Group(
        "installation",
        "This installation",
        "What describes this service as a whole.",
        (
            Entry(
                "log_level",
                "Level of the service log",
                "The least a line needs to be written.",
                changeable=True,
            ),
            Entry(
                "public_url",
                "Public address",
                "Where browsers and apps reach the service. Changes in the "
                "configuration, with a restart.",
                at_start=True,
            ),
            Entry(
                "connect_server",
                "Authorization server of connected apps",
                "None: no app connects. Changes in the configuration, with a restart.",
                at_start=True,
            ),
        ),
    ),
)

# The settings read at the start alone: what the process needs before it
# reads its database, what binds it to its machine, and what would let
# it widen its own trust. In no answer. The group ``installation`` shows
# two more that are read at the start alone.
AT_START: frozenset[str] = frozenset(
    {
        *("host", "port", "forwarded_allow_ips", "log_format"),
        *("data_dir", "storage", "database_url", "database_password_file"),
        *("database_tls", "database_ca_file", "database_start_wait"),
        *("key_provider", "key_file", "master_key"),
        *("discovery_internal_hosts", "sync_watchers", "metrics"),
        "password_hashes_at_once",
        *("connect_admin_url", "connect_allow_http"),
    }
)


# The file a secret may be read from instead, by the secret's name.
SECRET_FILES: dict[str, str] = {
    entry.name: entry.secret_file
    for group in GROUPS
    for entry in group.entries
    if entry.secret_file is not None
}


# The settings the database rules once it is their source.
CHANGEABLE: frozenset[str] = frozenset(
    entry.name for group in GROUPS for entry in group.entries if entry.changeable
)

# The settings of each step, which change together, by the step's name.
STEPS: dict[str, tuple[str, ...]] = {}
for _entry in (entry for group in GROUPS for entry in group.entries):
    if _entry.step is not None:
        STEPS[_entry.step] = (*STEPS.get(_entry.step, ()), _entry.name)

# The settings of a group that are not shown: in no answer, though they
# apply as any other.
NOT_SHOWN: frozenset[str] = frozenset(
    entry.name for group in GROUPS for entry in group.entries if not entry.shown
)

# The group of each setting of a group, by the setting's name.
GROUP_OF: dict[str, str] = {
    entry.name: group.name for group in GROUPS for entry in group.entries
}

# The entry of each setting of a group, by its name.
ENTRIES: dict[str, Entry] = {
    entry.name: entry for group in GROUPS for entry in group.entries
}


def variable(name: str) -> str:
    """The variable of the environment that names setting ``name``."""
    return f"{Settings.model_config.get('env_prefix', '')}{name.upper()}"


# What a field holds, as an answer names it.
Kind = Literal["integer", "number", "boolean", "text", "list", "secret"]


def setting_kind(annotation: Any) -> Kind:
    """What a field holds, as an answer names it."""
    found = [arg for arg in _parts(annotation) if arg is not type(None)]
    if any(arg is SecretStr for arg in found):
        return "secret"
    if any(get_origin(arg) is list for arg in found):
        return "list"
    if bool in found:
        return "boolean"
    if int in found:
        return "integer"
    if float in found:
        return "number"
    return "text"


def _parts(annotation: Any) -> tuple[Any, ...]:
    if get_origin(annotation) in (Union, types.UnionType):
        return get_args(annotation)
    return (annotation,)


def choices_of(annotation: Any) -> tuple[str, ...] | None:
    """The values a field may take, where its type names them."""
    for arg in _parts(annotation):
        if get_origin(arg) is Literal:
            return tuple(str(choice) for choice in get_args(arg))
    return None
