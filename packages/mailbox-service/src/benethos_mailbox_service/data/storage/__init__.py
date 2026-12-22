"""Persistence, split by subject. Callers import from here, not the modules.

``repositories`` holds them together and picks the implementation, a
protocol and an in-memory implementation per subject sit in a module of
their own, the in-memory base in ``table``. ``sql/`` holds the database
on SQLAlchemy Core, for the file of SQLite and for a schema on a
PostgreSQL server, ``sqlite/`` the file of SQLite and its old steps.
"""

from __future__ import annotations

from .accounts import AccountRepository, InMemoryAccountRepository
from .audit import AuditRepository, InMemoryAuditRepository
from .changes import ChangeLogRepository, InMemoryChangeLogRepository, LoggedChange
from .credentials import (
    CredentialRepository,
    EncryptedCredential,
    InMemoryCredentialRepository,
    InMemoryKeyRepository,
    KeyRepository,
    WrappedKey,
)
from .grants import Holder
from .idempotency import (
    IdempotencyRepository,
    InMemoryIdempotencyRepository,
    StoredResult,
)
from .index import (
    IndexChanges,
    IndexEntry,
    InMemoryMessageIndexRepository,
    MessageIndexRepository,
    ThreadChain,
)
from .links import InMemoryLinkRepository, LinkRepository, StoredLink
from .outbox import InMemoryOutboxRepository, OutboxRepository
from .passkeys import InMemoryPasskeyRepository, PasskeyRepository, StoredPasskey
from .passwords import InMemoryPasswordRepository, PasswordRepository, StoredPassword
from .recovery_codes import InMemoryRecoveryCodeRepository, RecoveryCodeRepository
from .repositories import (
    Records,
    Repositories,
    Store,
    open_repositories,
    repositories_on,
)
from .sends import InMemorySendLogRepository, SendLogRepository
from .settings import (
    InMemorySettingsRepository,
    SettingsRepository,
    SettingsState,
    Source,
    StoredSetting,
)
from .sql import (
    SCHEMA_VERSION,
    Availability,
    Database,
    Server,
    ServerPlace,
    SqlAccountRepository,
    SqlAuditRepository,
    SqlCallerRepository,
    SqlChangeLogRepository,
    SqlIdempotencyRepository,
    SqlLinkRepository,
    SqlMessageIndexRepository,
    SqlOutboxRepository,
    SqlPasskeyRepository,
    SqlPasswordRepository,
    SqlRecoveryCodeRepository,
    SqlRoleRepository,
    SqlSendLogRepository,
    SqlSettingsRepository,
    SqlTokenRepository,
    SqlTotpRepository,
    SqlUserRepository,
    SqlWebhookRepository,
    Table,
)
from .sqlite import (
    inspect_bytes,
    inspect_file,
    move_sidecars,
    remove_database_file,
    service_lock,
)
from .stores import (
    Claim,
    MoveError,
    check_move,
    claimed,
    file_claimed,
    file_store,
    migrate_file,
    move_records,
)
from .totp import InMemoryTotpRepository, StoredTotpDevice, TotpRepository
from .users import (
    CallerOfRepositories,
    CallerRepository,
    InMemoryRoleRepository,
    InMemoryTokenRepository,
    InMemoryUserRepository,
    RoleRepository,
    TokenCaller,
    TokenRepository,
    UserRepository,
)
from .webhooks import (
    Attempt,
    Delivery,
    InMemoryWebhookRepository,
    Sealed,
    WebhookRecord,
    WebhookRepository,
)

__all__ = [
    "Holder",
    "Availability",
    "AuditRepository",
    "InMemoryAuditRepository",
    "SqlAuditRepository",
    "AccountRepository",
    "Attempt",
    "ChangeLogRepository",
    "CredentialRepository",
    "Database",
    "Delivery",
    "EncryptedCredential",
    "IdempotencyRepository",
    "InMemoryAccountRepository",
    "InMemoryChangeLogRepository",
    "InMemoryCredentialRepository",
    "InMemoryIdempotencyRepository",
    "InMemoryKeyRepository",
    "InMemoryLinkRepository",
    "InMemoryMessageIndexRepository",
    "InMemoryOutboxRepository",
    "InMemoryPasswordRepository",
    "InMemoryRoleRepository",
    "InMemoryRecoveryCodeRepository",
    "InMemoryPasskeyRepository",
    "InMemorySettingsRepository",
    "InMemoryTotpRepository",
    "InMemorySendLogRepository",
    "InMemoryTokenRepository",
    "InMemoryUserRepository",
    "InMemoryWebhookRepository",
    "IndexChanges",
    "IndexEntry",
    "KeyRepository",
    "LinkRepository",
    "LoggedChange",
    "MessageIndexRepository",
    "OutboxRepository",
    "ThreadChain",
    "PasswordRepository",
    "Records",
    "Repositories",
    "RoleRepository",
    "SCHEMA_VERSION",
    "Sealed",
    "Server",
    "ServerPlace",
    "RecoveryCodeRepository",
    "SendLogRepository",
    "SqlAccountRepository",
    "SqlChangeLogRepository",
    "SqlIdempotencyRepository",
    "SqlLinkRepository",
    "SqlMessageIndexRepository",
    "SqlOutboxRepository",
    "SqlPasswordRepository",
    "SqlRoleRepository",
    "SqlRecoveryCodeRepository",
    "SqlPasskeyRepository",
    "SqlSettingsRepository",
    "SqlTotpRepository",
    "SqlSendLogRepository",
    "SqlCallerRepository",
    "SqlTokenRepository",
    "SqlUserRepository",
    "SqlWebhookRepository",
    "Table",
    "Store",
    "StoredPasskey",
    "StoredSetting",
    "StoredTotpDevice",
    "StoredPassword",
    "StoredLink",
    "StoredResult",
    "TokenRepository",
    "TokenCaller",
    "CallerRepository",
    "CallerOfRepositories",
    "PasskeyRepository",
    "SettingsRepository",
    "SettingsState",
    "Source",
    "TotpRepository",
    "UserRepository",
    "WebhookRecord",
    "WebhookRepository",
    "WrappedKey",
    "inspect_bytes",
    "inspect_file",
    "migrate_file",
    "Claim",
    "MoveError",
    "check_move",
    "move_records",
    "claimed",
    "file_claimed",
    "file_store",
    "move_sidecars",
    "open_repositories",
    "repositories_on",
    "remove_database_file",
    "service_lock",
]
