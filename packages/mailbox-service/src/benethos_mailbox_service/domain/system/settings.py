"""The settings that apply (docs/mailbox-service/concept/settings.md): those
the service reads while it runs, in five groups, each with its value and
where it comes from. The settings read at the start alone are in no
answer. A secret says whether it is set, never its value or the path of
its file.

Type, default and bounds come from the fields of ``Settings``, never
written again here. A test holds every field of ``Settings`` to one place:
an entry of a group, or ``AT_START``.
"""

from __future__ import annotations

import types
from dataclasses import dataclass
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import SecretStr

from ...config import Settings
from ...errors import ForbiddenError
from ..rights import Access

# What a value is, as an answer names it.
Kind = Literal["integer", "number", "boolean", "text", "list", "secret"]
# Where a value comes from: the default, or the environment or the
# settings file of the service, one word for both.
Origin = Literal["default", "outside"]
# A value as an answer holds it.
Value = int | float | bool | str | list[str] | None


@dataclass(frozen=True, slots=True)
class Entry:
    """One setting of a group: the field of ``Settings`` it shows, a label
    in words and a line of help. A secret names the field of its file as
    well, and shows whether either is set."""

    name: str
    label: str
    help: str
    secret_file: str | None = None


@dataclass(frozen=True, slots=True)
class Group:
    name: str
    title: str
    entries: tuple[Entry, ...]


GROUPS: tuple[Group, ...] = (
    Group(
        "limits",
        "Limits and sessions",
        (
            Entry(
                "rate_limit_per_minute",
                "Requests a minute",
                "Per API token or UI session. A burst of half as many passes "
                "at once. 0 switches the limit off.",
            ),
            Entry(
                "rate_limit_anonymous_per_minute",
                "Requests a minute without a credential",
                "Per client address. 0 switches the limit off.",
            ),
            Entry(
                "link_seconds",
                "Seconds a link to an attachment holds",
                "At most: share_attachment may ask for fewer.",
            ),
            Entry(
                "session_idle_hours",
                "Hours a session lives without a request",
                "A session of the UI ends after so long unused.",
            ),
            Entry(
                "session_max_hours",
                "Hours a session lives at most",
                "Used or not, a session of the UI ends after so long.",
            ),
            Entry(
                "sessions_per_user",
                "Sessions of one user",
                "At most. A new one ends the oldest.",
            ),
            Entry(
                "shown_once_minutes",
                "Minutes a secret shown once waits",
                "For the page that shows it.",
            ),
            Entry(
                "sign_in_failures",
                "Failed sign-ins before a lockout",
                "From one client address within the lockout time. Wrong "
                "API tokens and wrong UI passwords count alike.",
            ),
            Entry(
                "sign_in_lockout_minutes",
                "Minutes of a lockout",
                "How long an address that failed too often waits.",
            ),
            Entry(
                "sign_in_name_wait",
                "Seconds a user name waits",
                "After as many failures with that name from anywhere.",
            ),
            Entry(
                "discovery_per_minute",
                "Lookups of autodiscovery a minute",
                "Per user.",
            ),
            Entry(
                "thread_messages",
                "Messages of a thread",
                "At most, the newest.",
            ),
            Entry(
                "thread_references",
                "References kept to find a thread",
                "Of a message's References, the last ones, for the threads "
                "the service keeps itself (IMAP).",
            ),
        ),
    ),
    Group(
        "retention",
        "Retention",
        (
            Entry(
                "changes_days",
                "Days a change is kept",
                "A client that asks from an older point starts again from "
                "the current state.",
            ),
            Entry(
                "audit_days",
                "Days an audit record is kept",
                "Of sends and of administration. 0 keeps every record.",
            ),
            Entry(
                "outbox_retry_hours",
                "Hours the outbox tries a send",
                "After a job is due. Then it fails, and its draft stays.",
            ),
        ),
    ),
    Group(
        "connect",
        "Connected apps",
        (
            Entry(
                "connect_redirect_hosts",
                "Hosts a sign-in may go back to",
                "Over https.",
            ),
            Entry(
                "connect_loopback",
                "Back to this computer over http",
                "As a program on a person's own computer goes back.",
            ),
            Entry(
                "connect_second_factor",
                "A second factor for a connection",
                "Whether a user needs one to connect an app.",
            ),
            Entry(
                "connect_resources",
                "MCP servers whose tokens are taken",
                "Their public https addresses.",
            ),
        ),
    ),
    Group(
        "running",
        "Sync and delivery",
        (
            Entry(
                "sync_interval",
                "Seconds between two polls",
                "Of every folder by the sync worker. 0 switches it off.",
            ),
            Entry(
                "sync_idle",
                "Wait for a server to report a change",
                "Over IMAP IDLE or a JMAP server's event source.",
            ),
            Entry(
                "webhook_attempts",
                "Attempts at a webhook post",
                "Before its events are dropped.",
            ),
            Entry(
                "webhook_first_retry",
                "Seconds before the first retry of a post",
                "Doubled after each further failure.",
            ),
            Entry(
                "webhook_longest_retry",
                "Seconds between retries at most",
                "Not shorter than the first.",
            ),
            Entry(
                "webhook_timeout",
                "Seconds a receiver may take",
                "For one post.",
            ),
            Entry(
                "imap_requests_per_minute",
                "Requests a minute to an IMAP server",
                "Per account. An account's own limit wins.",
            ),
            Entry(
                "imap_burst",
                "Requests to an IMAP server at once",
                "Per account.",
            ),
            Entry(
                "imap_attempts",
                "Attempts at an IMAP server",
                "That does not answer, within one request.",
            ),
            Entry(
                "imap_first_pause",
                "Seconds an IMAP server rests first",
                "After the last attempt, doubled after each further failure.",
            ),
            Entry(
                "imap_longest_pause",
                "Seconds an IMAP server rests at most",
                "Not shorter than the first.",
            ),
            Entry(
                "discovery_ispdb",
                "Ask Thunderbird's ISPDB",
                "In autodiscovery. It tells Mozilla the domain being set up.",
            ),
            Entry(
                "providers",
                "Kinds of account that can be connected",
                "None named: every kind. Accounts connected before keep working.",
            ),
            Entry(
                "log_level",
                "Level of the service log",
                "The least a line needs to be written.",
            ),
        ),
    ),
    Group(
        "identities",
        "Sign-in with Microsoft and Google",
        (
            Entry(
                "oauth_microsoft_client_id",
                "Microsoft: client id",
                "An app of the operator. None: the project's app.",
            ),
            Entry(
                "oauth_microsoft_client_secret",
                "Microsoft: client secret",
                "Only for an app of the operator that has one.",
                secret_file="oauth_microsoft_client_secret_file",
            ),
            Entry(
                "oauth_microsoft_tenant",
                "Microsoft: who may sign in",
                "common, consumers, organizations, or one tenant.",
            ),
            Entry(
                "oauth_google_client_id",
                "Google: client id",
                "A client of the operator. None: Gmail over IMAP.",
            ),
            Entry(
                "oauth_google_client_secret",
                "Google: client secret",
                "Of that client.",
                secret_file="oauth_google_client_secret_file",
            ),
        ),
    ),
)

# The settings read at the start alone: what the process needs before it
# reads its database, what binds it to its machine, and what would let
# it widen its own trust. In no answer.
AT_START: frozenset[str] = frozenset(
    {
        *("host", "port", "public_url", "forwarded_allow_ips", "log_format"),
        *("data_dir", "storage", "database_url", "database_password_file"),
        *("database_tls", "database_ca_file", "database_start_wait"),
        *("key_provider", "key_file", "master_key"),
        *("discovery_internal_hosts", "sync_watchers", "metrics"),
        "password_hashes_at_once",
        *("connect_server", "connect_admin_url", "connect_allow_http"),
    }
)


# The file a secret may be read from instead, by the secret's name.
SECRET_FILES: dict[str, str] = {
    entry.name: entry.secret_file
    for group in GROUPS
    for entry in group.entries
    if entry.secret_file is not None
}


@dataclass(frozen=True, slots=True)
class Shown:
    """One setting as a caller sees it. ``value`` is None for a secret,
    ``set`` says whether it is given. ``origin`` is ``outside`` when the
    environment or the settings file names it."""

    name: str
    variable: str
    label: str
    help: str
    kind: Kind
    value: Value
    set: bool
    origin: Origin
    minimum: float | None = None
    exclusive_minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class ShownGroup:
    name: str
    title: str
    settings: tuple[Shown, ...]


class SettingsView:
    """The settings the service runs with, as a caller with
    ``get_settings`` sees them."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def groups(self, access: Access) -> list[ShownGroup]:
        """The five groups, each with its settings. A caller that came
        through a connected app is refused: the settings are the
        administration of the service."""
        access.require("get_settings")
        if access.connection is not None:
            raise ForbiddenError("an app cannot read the settings of the service")
        return applying(self._settings)


def applying(settings: Settings) -> list[ShownGroup]:
    """The five groups as ``settings`` fill them, for a caller already
    allowed to read them."""
    return [
        ShownGroup(
            group.name,
            group.title,
            tuple(_shown(settings, entry) for entry in group.entries),
        )
        for group in GROUPS
    ]


def _shown(settings: Settings, entry: Entry) -> Shown:
    named = settings.model_fields_set
    if entry.secret_file is not None:
        given = (
            getattr(settings, entry.name) is not None
            or getattr(settings, entry.secret_file) is not None
        )
        outside = entry.name in named or entry.secret_file in named
        return Shown(
            name=entry.name,
            variable=variable(entry.name),
            label=entry.label,
            help=entry.help,
            kind="secret",
            value=None,
            set=given,
            origin="outside" if outside else "default",
        )
    field = Settings.model_fields[entry.name]
    bounds = _bounds(field.metadata)
    return Shown(
        name=entry.name,
        variable=variable(entry.name),
        label=entry.label,
        help=entry.help,
        kind=setting_kind(field.annotation),
        value=_value(getattr(settings, entry.name)),
        set=True,
        origin="outside" if entry.name in named else "default",
        minimum=bounds.get("minimum"),
        exclusive_minimum=bounds.get("exclusive_minimum"),
        maximum=bounds.get("maximum"),
        choices=_choices(field.annotation),
    )


def variable(name: str) -> str:
    """The variable of the environment that names setting ``name``."""
    return f"{Settings.model_config.get('env_prefix', '')}{name.upper()}"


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


def _choices(annotation: Any) -> tuple[str, ...] | None:
    for arg in _parts(annotation):
        if get_origin(arg) is Literal:
            return tuple(str(choice) for choice in get_args(arg))
    return None


# The bounds of a field as pydantic keeps them, and their names here.
_BOUNDS = (("ge", "minimum"), ("gt", "exclusive_minimum"), ("le", "maximum"))


def _bounds(metadata: list[Any]) -> dict[str, float]:
    found: dict[str, float] = {}
    for item in metadata:
        for attribute, name in _BOUNDS:
            bound = getattr(item, attribute, None)
            if isinstance(bound, int | float):
                found[name] = float(bound)
    return found


def _value(value: object) -> Value:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, list):
        return [str(item) for item in value]
    return str(value)
