"""The token's user, its accounts and what it may do on each: ``/v1/me``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .accounts import Marks


@dataclass(frozen=True, slots=True)
class Sending:
    """One grant that allows sending from an account: to whom, how many in
    24 hours, how many of those are left. None: no narrowing."""

    recipients: tuple[str, ...] | None
    max_per_day: int | None
    left: int | None


@dataclass(frozen=True, slots=True)
class MeAccount:
    id: str
    email: str
    display_name: str | None
    operations: frozenset[str]
    warnings: frozenset[str]
    sending: tuple[Sending, ...] = ()
    # What the account can do beyond reading its inbox, e.g. "read_state",
    # "move", "search", "drafts". None: a service that does not say.
    capabilities: frozenset[str] | None = None
    # The marks it reads and writes. None: a service that does not say.
    marks: Marks | None = None
    # "connected", "needs_reauth" or "unreachable".
    status: str = "connected"
    # The last sync pass that succeeded, None for none since the start.
    last_sync_at: datetime | None = None
    # Not connected, or its last sync pass failed: calls on it may fail.
    attention: bool = False


@dataclass(frozen=True, slots=True)
class MeConnection:
    """The connected app a caller came through: its id, its name, and the
    addresses its token was made for, of those the service takes."""

    app_id: str
    app_name: str
    resources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Me:
    """The token's user: its accounts with what it may do on each, and
    what it may do beyond one account."""

    user_id: str
    name: str
    accounts: list[MeAccount]
    operations: frozenset[str]
    # The connected app the caller came through. None for an API token,
    # and from a service that does not say.
    connection: MeConnection | None = None
    # The addresses the MCP server may fetch a file to attach from for the
    # caller, the installation's first. Empty from a service that sends none.
    attach_urls: tuple[str, ...] = ()
    # The user's own description. None while none is set, and from a
    # service that sends none.
    description: str | None = None
