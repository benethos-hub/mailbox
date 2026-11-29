"""Provider adapters and what they share.

``base`` holds the contract, ``rules`` what every adapter answers the
same way, ``connections`` how each kind of account is connected, and
``guard``, ``settings``, ``sender`` and ``mailserver`` what several
adapters build on. ``registry`` picks the adapter of an account.

One directory per provider, named like its registry key. Inside it:
``provider.py`` (the adapter), ``mappers.py`` where a foreign format is
translated (pure functions, testable offline), the rest one module per
subject, and a narrow export in ``__init__.py``. Everything outside
``data/providers/`` reaches an adapter through :func:`build_provider`,
never by importing a provider module.
"""

from __future__ import annotations

from .base import (
    PROTOCOLS,
    Capability,
    CredentialReader,
    Deletes,
    Deltas,
    Drafts,
    FindsSent,
    FlagChanges,
    FolderChanges,
    KeepsSent,
    Places,
    ProviderSettings,
    Reads,
    Sends,
    ServerNames,
    Summaries,
    ThreadHeaders,
    ThreadMessages,
    Threads,
    TokenSource,
    Watches,
    Writes,
)
from .connections import CONNECTIONS, connection_of
from .guard import Pace, Timing
from .registry import (
    ProviderFactory,
    ServerProbe,
    build_provider,
    probe_server,
    project_client_id,
    settings_defaults,
    settings_from_servers,
    sign_in,
)
from .rules import is_emulated_all
from .settings import AUTHSERV_ID, hosts_in

__all__ = [
    "AUTHSERV_ID",
    "Capability",
    "CredentialReader",
    "FolderChanges",
    "Reads",
    "Deletes",
    "Deltas",
    "Drafts",
    "FlagChanges",
    "Sends",
    "KeepsSent",
    "FindsSent",
    "Watches",
    "Writes",
    "PROTOCOLS",
    "Pace",
    "Timing",
    "Places",
    "ProviderFactory",
    "ProviderSettings",
    "ServerProbe",
    "ServerNames",
    "Summaries",
    "ThreadHeaders",
    "ThreadMessages",
    "Threads",
    "TokenSource",
    "build_provider",
    "hosts_in",
    "is_emulated_all",
    "probe_server",
    "project_client_id",
    "settings_defaults",
    "settings_from_servers",
    "sign_in",
    "CONNECTIONS",
    "connection_of",
]
