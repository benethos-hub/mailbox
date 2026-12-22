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

from dataclasses import dataclass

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
                "A new one ends the oldest. It applies at a user's next sign-in.",
                changeable=True,
            ),
            Entry(
                "shown_once_minutes",
                "Minutes a secret shown once waits",
                "A secret is shown once so long. One shown before keeps its time.",
                changeable=True,
            ),
            Entry(
                "sign_in_failures",
                "Failed sign-ins before a lockout",
                "They are counted from one client address within the lockout time. "
                "Wrong API tokens and wrong UI passwords count alike.",
                changeable=True,
            ),
            Entry(
                "sign_in_lockout_minutes",
                "Minutes of a lockout",
                "A locked address waits so long. One locked before keeps its end.",
                changeable=True,
            ),
            Entry(
                "sign_in_name_wait",
                "Seconds a user name waits",
                "A user name waits so long after as many failures with it from "
                "anywhere. A name that waits already keeps its end.",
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
                "They are counted per API token or UI session. A burst of half as "
                "many passes at once. 0 switches the limit off.",
                changeable=True,
            ),
            Entry(
                "rate_limit_anonymous_per_minute",
                "Requests a minute without a credential",
                "They are counted per client address. 0 switches the limit off.",
                changeable=True,
            ),
            Entry(
                "discovery_per_minute",
                "Lookups of autodiscovery a minute",
                "They are counted per user. A change applies to the next lookup.",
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
                "A link holds so long at most, and share_attachment may ask for "
                "less. A link shared before keeps its end.",
                changeable=True,
            ),
            Entry(
                "thread_messages",
                "Messages of a thread",
                "A thread shows so many, the newest. It applies to the next read.",
                changeable=True,
            ),
            Entry(
                "thread_references",
                "References kept to find a thread",
                "The last ones of a message's References are kept, for the threads "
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
                "A client that asks from an older point starts again from the "
                "current state.",
                changeable=True,
            ),
            Entry(
                "audit_days",
                "Days an audit record is kept",
                "It holds for sends and administration. 0 keeps every record.",
                changeable=True,
            ),
        ),
    ),
    Group(
        "delivery",
        "Sending and webhooks",
        (
            "How long and how often the service tries to send a mail or to "
            "post to a webhook, and where a file to attach may come from."
        ),
        (
            Entry(
                "outbox_retry_hours",
                "Hours the outbox tries a send",
                "It counts from when a job is due. Then the send fails, and its "
                "draft stays.",
                changeable=True,
            ),
            Entry(
                "webhook_attempts",
                "Attempts at a webhook post",
                "A post is tried so often before its events are dropped.",
                changeable=True,
            ),
            Entry(
                "webhook_first_retry",
                "Seconds before the first retry of a post",
                "The wait is doubled after each further failure.",
                changeable=True,
            ),
            Entry(
                "webhook_longest_retry",
                "Seconds between retries at most",
                "It is not shorter than the first retry.",
                changeable=True,
            ),
            Entry(
                "webhook_timeout",
                "Seconds a receiver may take",
                "A receiver has so long to answer one post.",
                changeable=True,
            ),
            Entry(
                "attach_urls",
                "Addresses a file to attach may be fetched from",
                "The MCP server fetches from them for every caller, beside a "
                "user's own addresses. They use https, http only for this "
                "computer.",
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
                "The sync worker polls every folder so often. 0 switches the "
                "syncing off. A change applies from the next round.",
                changeable=True,
            ),
            Entry(
                "sync_idle",
                "Wait for a server to report a change",
                "The server reports a change over IMAP IDLE or a JMAP server's "
                "event source. A change applies from the next round.",
                changeable=True,
            ),
            Entry(
                "imap_requests_per_minute",
                "Requests a minute to an IMAP server",
                "They are counted per account. An account's own limit wins.",
                changeable=True,
            ),
            Entry(
                "imap_burst",
                "Requests to an IMAP server at once",
                "They are counted per account.",
                changeable=True,
            ),
            Entry(
                "imap_attempts",
                "Attempts at an IMAP server",
                "A server that does not answer is tried so often within one request.",
                changeable=True,
            ),
            Entry(
                "imap_first_pause",
                "Seconds an IMAP server rests first",
                "A server rests so long first, doubled after each further failure.",
                changeable=True,
            ),
            Entry(
                "imap_longest_pause",
                "Seconds an IMAP server rests at most",
                "It is not shorter than the first pause.",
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
                "With none named, every kind can be connected. Accounts connected "
                "before keep working.",
                changeable=True,
            ),
            Entry(
                "discovery_ispdb",
                "Ask Thunderbird's ISPDB",
                "Autodiscovery asks it, which tells Mozilla the domain being set up.",
                changeable=True,
            ),
            Entry(
                "oauth_microsoft_client_id",
                "Microsoft: client id",
                "It is the operator's app. With none, the project's app signs in.",
                changeable=True,
                step="microsoft",
            ),
            Entry(
                "oauth_microsoft_client_secret",
                "Microsoft: client secret",
                "It is needed only for an app of the operator that has one.",
                secret_file="oauth_microsoft_client_secret_file",
                changeable=True,
                step="microsoft",
            ),
            Entry(
                "oauth_microsoft_tenant",
                "Microsoft: who may sign in",
                "It is common, consumers, organizations, or one tenant.",
                changeable=True,
                step="microsoft",
            ),
            Entry(
                "oauth_google_client_id",
                "Google: client id",
                "It is the operator's own client. With none, Gmail uses IMAP.",
                changeable=True,
                step="google",
            ),
            Entry(
                "oauth_google_client_secret",
                "Google: client secret",
                "The secret of that client.",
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
                "A sign-in goes back to them over https.",
                changeable=True,
            ),
            Entry(
                "connect_loopback",
                "Back to this computer over http",
                "That is how a program on a person's own computer goes back.",
                changeable=True,
            ),
            Entry(
                "connect_second_factor",
                "A second factor for a connection",
                "When on, a user needs one to connect an app.",
                changeable=True,
            ),
            Entry(
                "connect_resources",
                "MCP servers whose tokens are taken",
                "They are named by their public https addresses.",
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
                "A line is written from this level up.",
                changeable=True,
            ),
            Entry(
                "public_url",
                "Public address",
                "Browsers and apps reach the service there. It changes in the "
                "configuration, with a restart.",
                at_start=True,
            ),
            Entry(
                "connect_server",
                "Authorization server of connected apps",
                "With none, no app connects. It changes in the configuration, with "
                "a restart.",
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
