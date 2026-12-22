"""``Services``: every service of the domain, as the web layer and the
command line reach them."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ..data.connect import AuthorizationServer
from ..data.models import ProviderType
from ..data.protocols import OAuthClient
from ..data.secrets import CredentialVault
from ..data.storage import MessageIndexRepository, Repositories, Store
from ..domain.accounts import AccountService, Adapters, OAuthService
from ..domain.activity import ActivityLog, Audit
from ..domain.auth import AuthService
from ..domain.changes import ChangeFeed
from ..domain.connect import ConnectService, UnusedApps
from ..domain.discovery import DiscoveryService
from ..domain.mailbox import AttachmentLinks, MailboxService, OutboxRunner
from ..domain.settings import SettingsView
from ..domain.sync import SyncService, SyncWorker
from ..domain.system import RecoveryKey, ServiceLog, StatusService
from ..domain.users import (
    AttachUrlService,
    ConnectionService,
    PasskeyService,
    PasswordService,
    RoleService,
    SecondFactorService,
    TokenService,
    TotpService,
    UserService,
    ZoneService,
)
from ..domain.webhooks import WebhookDispatcher, WebhookService


@dataclass(frozen=True, slots=True)
class Services:
    accounts: AccountService
    adapters: Adapters
    auth: AuthService
    users: UserService
    roles: RoleService
    zones: ZoneService
    attach_urls: AttachUrlService
    tokens: TokenService
    # The apps users connected, listed and ended. Without an
    # authorization server it knows none.
    connections: ConnectionService
    passwords: PasswordService
    factors: SecondFactorService
    totp: TotpService
    passkeys: PasskeyService
    mailbox: MailboxService
    links: AttachmentLinks
    discovery: DiscoveryService
    sync: SyncService
    index: MessageIndexRepository  # the store behind sync
    changes: ChangeFeed
    vault: CredentialVault
    oauth: OAuthService
    webhooks: WebhookService
    deliveries: WebhookDispatcher
    status: StatusService
    recovery: RecoveryKey
    log: ServiceLog
    # The settings that apply, as a caller with get_settings sees them.
    settings: SettingsView
    # The audit of administration, read by list_activity.
    audit: Audit
    # Every repository behind the services, closed with them.
    repositories: Repositories
    activity: ActivityLog = field(default_factory=ActivityLog)
    worker: SyncWorker | None = None
    # Sends what waits in the outbox, while the app serves.
    outbox: OutboxRunner | None = None
    oauth_clients: Mapping[ProviderType, OAuthClient] = field(default_factory=dict)
    # The authorization server of connected apps, None without one.
    authorization: AuthorizationServer | None = None
    # The sign-in and the consent of connected apps, None without a
    # server that hands them to this service.
    connect: ConnectService | None = None
    # Removes the registered apps nobody connected with, once a day while
    # the app serves. None without a server that keeps both.
    apps: UnusedApps | None = None
    # What removes records older than the days to keep: the audit, the
    # change feed, the audit of sends, the ended sends of the outbox, and
    # the links used or ended. Each runs once when the service starts,
    # then as new records come in.
    purges: tuple[Callable[[], None], ...] = ()
    # What runs once when the service starts alone on its database
    # (``serving``), before it takes a request: the direct sends a stopped
    # service left in progress, settled.
    at_start: tuple[Callable[[], object], ...] = ()

    @property
    def store(self) -> Store | None:
        """What holds the records, for a backup. None in memory."""
        return self.repositories.store

    async def aclose(self) -> None:
        """Every connection and the database, when the service stops."""
        await self.adapters.close()
        close = getattr(self.oauth_clients, "close", None)
        if close is not None:
            await close()
        else:
            for client in self.oauth_clients.values():
                await client.close()
        if self.authorization is not None:
            await self.authorization.close()
        self.close()

    def close(self) -> None:
        """The store alone: for the command line, which connects to
        nothing."""
        self.repositories.close()
