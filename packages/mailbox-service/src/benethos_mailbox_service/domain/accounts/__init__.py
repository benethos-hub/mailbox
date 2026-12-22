"""Mail accounts: connect, change, verify and delete them under the
caller's rights (``AccountService``), the live adapter of each
(``Adapters``), and connecting by OAuth (``OAuthService``).
"""

from __future__ import annotations

from .abilities import (
    NEEDS,
    Needs,
    deletes,
    deltas,
    drafts,
    finds_sent,
    for_delete,
    for_list,
    for_update,
    keeps_sent,
    of_account,
    operations,
    sends,
    threads,
    watches,
    writes,
)
from .adapters import Adapters
from .connections import connection_of, connections, takes_server_name
from .device import DeviceSignIn
from .oauth import OAuthService, SignInStart
from .service import AccountHooks, AccountService, Rename, SeenName, SeenNames

__all__ = [
    "NEEDS",
    "AccountHooks",
    "AccountService",
    "Rename",
    "SeenName",
    "SeenNames",
    "Adapters",
    "DeviceSignIn",
    "Needs",
    "OAuthService",
    "SignInStart",
    "deletes",
    "deltas",
    "drafts",
    "for_delete",
    "for_list",
    "for_update",
    "of_account",
    "operations",
    "finds_sent",
    "keeps_sent",
    "sends",
    "threads",
    "watches",
    "writes",
    "connection_of",
    "takes_server_name",
    "connections",
]
