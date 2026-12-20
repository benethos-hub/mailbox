"""The services of the domain, built on the records and the way out:
``build_services``, the one place that wires them together."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial

from ..common.clock import utc_now
from ..config import Settings
from ..data.connect import AuthorizationServer, KeepsApps, KeepsConnections
from ..data.logbook import LogBook
from ..data.models import OutboxJob, ProviderType
from ..data.protocols import Lookup, OAuthClient, Resolve, SafeFetcher
from ..data.providers import ProviderFactory
from ..data.secrets import CredentialVault, KeyProvider, PasswordHasher
from ..data.storage import Repositories, open_repositories
from ..domain.accounts import AccountHooks, AccountService, Adapters, OAuthService
from ..domain.activity import ActivityLog
from ..domain.auth import (
    HASH_LABEL,
    AuthService,
    ConnectionTokens,
    Passkeys,
    Passwords,
    RecoveryCodes,
    SecondFactors,
    SignInThrottle,
    Totp,
)
from ..domain.changes import ChangeFeed
from ..domain.connect import UnusedApps
from ..domain.discovery import DiscoveryService
from ..domain.mailbox import (
    AttachmentLinks,
    Idempotency,
    MailboxService,
    OutboxRunner,
    SendControl,
)
from ..domain.rights import Access, connection_of
from ..domain.sync import SyncService, SyncWorker
from ..domain.system import (
    LiveSettings,
    RecoveryKey,
    SecretProbe,
    ServiceLog,
    SettingsView,
    StatusService,
)
from ..domain.users import (
    ConnectionService,
    Effective,
    PasskeyService,
    PasswordService,
    RoleService,
    SecondFactorService,
    TokenService,
    TotpService,
    UserRules,
    UserService,
    ZoneService,
)
from ..domain.webhooks import WebhookDispatcher, WebhookService
from . import providers, secrets
from .services import Services
from .storage import server_of, storage


def build_services(
    settings: Settings,
    provider_factory: ProviderFactory | None = None,
    discovery: DiscoveryService | None = None,
    oauth_clients: Mapping[ProviderType, OAuthClient] | None = None,
    resolve: Resolve | None = None,
    lookup: Lookup | None = None,
    password_hasher: PasswordHasher | None = None,
    keys: KeyProvider | None = None,
    clock: Callable[[], datetime] = utc_now,
    logbook: LogBook | None = None,
    authorization: AuthorizationServer | None = None,
    take: bool = True,
) -> Services:
    """``resolve`` answers DNS for the host check that autodiscovery and the
    hosts of an account pass (CONCEPT 5.8, rule 6), ``lookup`` the same
    for the check at every connection to a mail server, which adapters
    make without ``provider_factory``. Tests hand in tables. ``keys``
    replaces the key provider the settings name, ``clock`` the time of
    every service. ``logbook`` holds the log lines the log page shows:
    ``serve`` hands in the one its log writes to. ``authorization``
    replaces the authorization server the settings name. ``take``: the
    settings without a row in the database taken from the configuration,
    as a service does at its start, not a command that administers."""
    repositories = open_repositories(
        settings.storage, settings.database_path, server_of(settings)
    )
    try:
        records = storage(repositories, settings, clock)
        vault = secrets.vault(repositories, settings, records.activity, keys)
        live = LiveSettings(
            settings,
            repositories.settings,
            records.activity,
            clock=clock,
            check=providers.offered_providers,
            seals=vault,
        )
        if take:
            live.take_once()
        records.audit.keep_for(lambda: live.current().audit_days)
        base = _Base(settings, repositories, records.activity, clock, live)
        fetcher = providers.guard(settings, resolve, lookup)
        clients = (
            oauth_clients
            if oauth_clients is not None
            else providers.OAuthClients(lambda: live.current())
        )
        changes = ChangeFeed(
            repositories.changes,
            days=lambda: live.current().changes_days,
            clock=clock,
            activity=records.activity,
        )
        adapters = Adapters(
            repositories.accounts,
            vault,
            provider_factory or providers.provider_factory(settings, fetcher, live),
            oauth=clients,
            changes=changes,
            activity=records.activity,
        )
        # A kind the settings name wrongly stops the start.
        providers.offered_providers(live.current())

        def offered() -> frozenset[ProviderType] | None:
            return providers.offered_providers(live.current())

        server = authorization or providers.build_authorization(settings)
        services = _Domain(
            base,
            vault,
            changes,
            adapters,
            fetcher,
            password_hasher,
            offered,
            resolve,
            server,
        )
        return Services(
            accounts=services.accounts,
            adapters=adapters,
            auth=services.auth,
            users=services.users,
            roles=services.roles,
            zones=services.zones,
            tokens=services.tokens,
            connections=services.connections,
            passwords=services.passwords,
            factors=services.factors,
            totp=services.totp,
            passkeys=services.passkeys,
            mailbox=services.mailbox,
            links=services.links,
            discovery=discovery
            or providers.build_discovery(
                settings, fetcher, records.activity, offered=offered, live=base.live
            ),
            sync=services.sync,
            index=repositories.index,
            changes=changes,
            worker=services.worker,
            outbox=services.outbox,
            vault=vault,
            oauth=OAuthService(
                services.accounts,
                adapters,
                clients,
                clock=clock,
                activity=records.activity,
            ),
            webhooks=services.webhooks,
            deliveries=services.deliveries,
            status=StatusService(
                services.accounts,
                services.sync,
                services.worker,
                services.webhooks,
                outbox=repositories.outbox,
                clock=clock,
                storage=(
                    repositories.store.unavailable
                    if repositories.store is not None
                    else None
                ),
                outages=lambda: records.outages.count,
                authorization=server.ready if server is not None else None,
            ),
            recovery=RecoveryKey(services.auth, vault),
            log=ServiceLog(logbook or LogBook(), records.activity),
            settings=SettingsView(
                live,
                services.auth,
                repositories.accounts.count,
                SecretProbe(adapters, providers.candidate_client),
            ),
            audit=records.audit,
            repositories=repositories,
            activity=records.activity,
            oauth_clients=clients,
            authorization=server,
            connect=providers.build_connect(
                live, server, services.auth, repositories.users, records.activity
            ),
            apps=(
                UnusedApps(server, repositories.users, records.activity, clock=clock)
                if isinstance(server, KeepsApps)
                and isinstance(server, KeepsConnections)
                else None
            ),
            at_start=(services.sends.settle_interrupted,),
            purges=(
                records.activity.purge,
                changes.purge,
                services.sends.purge,
                services.mailbox.outgoing.jobs.purge,
                services.links.purge,
            ),
        )
    except BaseException:
        # A part that cannot be built, such as a client secret file that
        # is missing, leaves no database open behind it.
        repositories.close()
        raise


@dataclass(frozen=True)
class _Base:
    """What every service is built on."""

    settings: Settings
    repositories: Repositories
    activity: ActivityLog
    clock: Callable[[], datetime]
    live: LiveSettings


class _Domain:
    """The services of the domain on ``base``, built in the order in which
    they need each other."""

    def __init__(
        self,
        base: _Base,
        vault: CredentialVault,
        changes: ChangeFeed,
        adapters: Adapters,
        fetcher: SafeFetcher,
        password_hasher: PasswordHasher | None,
        offered: providers.Offered,
        resolve: Resolve | None,
        server: AuthorizationServer | None = None,
    ) -> None:
        self._base = base
        self._vault = vault
        self._changes = changes
        self._adapters = adapters
        self._fetcher = fetcher
        repositories = base.repositories
        clock, activity = base.clock, base.activity
        self.sync = SyncService(
            adapters,
            repositories.index,
            feed=changes,
            clock=clock,
            activity=activity,
            references=lambda: base.live.current().thread_references,
        )
        factors = SecondFactors(
            Totp(repositories.totp, vault, clock=clock),
            Passkeys(repositories.passkeys, clock=clock),
            RecoveryCodes(
                repositories.recovery_codes,
                partial(vault.keyed_hash, HASH_LABEL),
                clock=clock,
            ),
        )
        self.auth = _auth(base, password_hasher, factors, server)
        self.sends = SendControl(
            repositories.sends,
            clock=clock,
            activity=activity,
            days=lambda: base.live.current().audit_days,
            transaction=(
                repositories.store.transaction
                if repositories.store is not None
                else None
            ),
        )
        rules = UserRules(repositories.users, repositories.roles)
        self.passwords = PasswordService(repositories.users, self.auth, rules, activity)
        self.factors = SecondFactorService(
            repositories.users, self.auth, factors, rules, activity
        )
        self.totp = TotpService(repositories.users, self.auth, factors, rules, activity)
        self.passkeys = PasskeyService(
            repositories.users, self.auth, factors, rules, activity
        )
        self.tokens = TokenService(repositories.tokens, self.auth, rules, activity)
        self.roles = RoleService(repositories.roles, rules, activity)
        self.zones = ZoneService(repositories.users)
        self.connections = ConnectionService(
            server if isinstance(server, KeepsConnections) else None,
            self.auth.connections,
            repositories.users,
            rules,
            activity,
            # The outbox is built below, and asked only once one ends.
            lambda user, through: self.mailbox.outgoing.jobs.cancel_connection(
                user, through
            ),
        )
        self.users = UserService(
            repositories.users,
            repositories.roles,
            repositories.tokens,
            repositories.webhooks,
            self.auth,
            self.passwords,
            Effective(adapters, sent=self.sends.sent_recently, synced=self.sync.state),
            rules,
            activity,
            self.connections,
        )
        self.worker = _worker(base, adapters, self.sync)
        self.accounts = self._account_service(offered)
        self.webhooks = WebhookService(
            repositories.webhooks, vault, changes, clock=clock, activity=activity
        )
        self.mailbox = MailboxService(
            adapters,
            self.sync,
            Idempotency(
                repositories.idempotency,
                repositories.sends,
                clock=clock,
                activity=activity,
            ),
            self.sends,
            clock=clock,
            activity=activity,
            thread_messages=lambda: base.live.current().thread_messages,
            outbox=repositories.outbox,
            outbox_retry_hours=lambda: base.live.current().outbox_retry_hours,
        )
        self.links = AttachmentLinks(
            repositories.links,
            self.mailbox,
            self.auth,
            seconds=lambda: base.live.current().link_seconds,
            clock=clock,
            activity=activity,
            connected=self.connections.holds,
        )
        self.deliveries = self._dispatcher(resolve)
        outgoing = self.mailbox.outgoing
        self.outbox = OutboxRunner(
            outgoing.outbox,
            outgoing.queued,
            self.sends,
            self._access_for_job,
            clock=clock,
            activity=activity,
            purge=outgoing.jobs.purge,
        )

    def _access_for_job(self, job: OutboxJob) -> Access | None:
        """What the user who queued a job may do now: through the token it
        was queued with, which must still hold, through a connection as
        long as its user could connect now, or as the user of the UI."""
        if job.credential_id is None:
            return self.auth.access_of(job.user_id)
        app_id = connection_of(job.credential_id)
        if app_id is not None:
            return self.auth.connected.access(job.user_id, app_id)
        access = self.auth.token_access(job.credential_id, "the outbox")
        if access is None or access.user_id != job.user_id:
            return None
        return access

    def _account_service(self, offered: providers.Offered) -> AccountService:
        worker, sync = self.worker, self.sync

        def deleted(account_id: str) -> None:
            sync.forget_account(account_id)
            worker.forget(account_id)

        def removed(access: Access, account_id: str) -> None:
            self.users.account_removed(access, account_id)
            # Built after the accounts, reached once an account is removed.
            self.webhooks.account_removed(access, account_id)

        hooks = AccountHooks(
            on_delete=deleted,
            on_remove=removed,
            on_connect=self.users.connected,
            on_ready=worker.take_up,
            check_host=self._fetcher.checked_address,
        )
        return AccountService(
            self._base.repositories.accounts,
            self._vault,
            self._adapters,
            hooks,
            idempotency=self._base.repositories.idempotency,
            changes=self._changes,
            activity=self._base.activity,
            offered=offered,
        )

    def _dispatcher(self, resolve: Resolve | None) -> WebhookDispatcher:
        settings, live = self._base.settings, self._base.live
        return WebhookDispatcher(
            self._base.repositories.webhooks,
            self._vault,
            self._changes,
            providers.poster(settings, resolve, live),
            access_of=self.auth.access_of,
            account_ids=self._adapters.ids,
            hearing=self.mailbox.hearing_now,
            retries=providers.webhook_retries(live),
            clock=self._base.clock,
            activity=self._base.activity,
        )


def _auth(
    base: _Base,
    password_hasher: PasswordHasher | None,
    factors: SecondFactors,
    server: AuthorizationServer | None = None,
) -> AuthService:
    """The auth service. With ``server`` it takes the tokens of connected
    apps for the resources of the settings."""
    settings, repositories, clock = base.settings, base.repositories, base.clock
    live = base.live

    def failures() -> int:
        return live.current().sign_in_failures

    def lockout() -> timedelta:
        return timedelta(minutes=live.current().sign_in_lockout_minutes)

    def name_wait() -> timedelta:
        return timedelta(seconds=live.current().sign_in_name_wait)

    return AuthService(
        repositories.users,
        repositories.roles,
        repositories.tokens,
        Passwords(
            repositories.passwords,
            password_hasher,
            clock=clock,
            at_once=settings.password_hashes_at_once,
        ),
        clock=clock,
        throttle=SignInThrottle(failures, window=lockout, lockout=lockout, clock=clock),
        names=SignInThrottle(failures, window=lockout, lockout=name_wait, clock=clock),
        activity=base.activity,
        factors=factors,
        callers=repositories.callers,
        connections=(
            ConnectionTokens(
                server, lambda: base.live.current().connect_resources, clock=clock
            )
            if server is not None
            else None
        ),
        connect_second_factor=lambda: base.live.current().connect_second_factor,
    )


def _worker(base: _Base, adapters: Adapters, sync: SyncService) -> SyncWorker:
    """The background sync, always built: an interval of 0 in the settings
    switches it off while it runs, and a number on again."""
    live = base.live
    return SyncWorker(
        adapters,
        sync,
        interval=lambda: live.current().sync_interval,
        push=lambda: live.current().sync_idle,
        watchers=base.settings.sync_watchers,
        clock=base.clock,
        activity=base.activity,
    )
