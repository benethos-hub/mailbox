"""The way out to mail servers and providers: the guard of every
connection to a host a user typed, the adapters' factory, the OAuth apps,
the kinds of account offered, autodiscovery, and the authorization
server of connected apps."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from functools import partial

import anyio

from benethos_mailbox_common.log import redact

from ..config import Settings
from ..data.connect import AuthorizationServer, HandsSignIn, HydraAuthorizationServer
from ..data.discovery import DiscoverySource, default_sources, preset_hosts
from ..data.models import ProviderType
from ..data.protocols import (
    ApiClient,
    App,
    BesideClient,
    Lookup,
    OAuthClient,
    Resolve,
    SafeFetcher,
    WebhookPoster,
    host_addresses,
    host_addresses_now,
)
from ..data.providers import (
    Pace,
    ProviderFactory,
    build_provider,
    probe_server,
    project_client_id,
    sign_in,
)
from ..data.storage import UserRepository
from ..domain.activity import ActivityLog
from ..domain.auth import AuthService
from ..domain.connect import ConnectService
from ..domain.discovery import DiscoveryService
from ..domain.settings import LiveSettings
from ..domain.webhooks import Retries
from ..errors import MailboxServiceError


def guard(
    settings: Settings, resolve: Resolve | None, lookup: Lookup | None
) -> SafeFetcher:
    """One guard for every connection the service makes to a host a user
    typed: the lookups of autodiscovery and the servers of an account.
    ``resolve`` and ``lookup`` answer DNS in its place, for tests."""
    return SafeFetcher(
        resolve=resolve or host_addresses,
        internal_hosts=settings.discovery_internal_hosts,
        lookup=lookup or host_addresses_now,
    )


def poster(
    settings: Settings, resolve: Resolve | None, live: LiveSettings | None = None
) -> WebhookPoster:
    """What posts the webhooks, with the same check of their hosts. ``live``
    gives the timeout at each post, without it the settings' number holds."""
    return WebhookPoster(
        resolve=resolve or host_addresses,
        timeout=(
            (lambda: live.current().webhook_timeout)
            if live is not None
            else settings.webhook_timeout
        ),
    )


def provider_factory(
    settings: Settings, fetcher: SafeFetcher, live: LiveSettings
) -> ProviderFactory:
    """The adapters, each connection checked by ``fetcher``, paced as the
    settings say when a step begins."""

    def pace() -> Pace:
        now = live.current()
        return Pace(
            now.imap_requests_per_minute,
            now.imap_burst,
            attempts=now.imap_attempts,
            first_pause=now.imap_first_pause,
            longest_pause=now.imap_longest_pause,
        )

    return partial(
        build_provider,
        pick=fetcher.connect_address,
        watchers=anyio.CapacityLimiter(settings.sync_watchers),
        pace=pace,
    )


def build_authorization(settings: Settings) -> AuthorizationServer | None:
    """The authorization server the settings name, None without one."""
    if settings.connect_server != "hydra" or not settings.connect_admin_url:
        return None
    client = BesideClient(allow_http=settings.connect_allow_http)
    return HydraAuthorizationServer(settings.connect_admin_url, client)


def oauth_app(settings: Settings, provider: ProviderType) -> App | None:
    """The OAuth app the settings name for ``provider``. Without one, the
    project's app, a public client (CONCEPT 5.4), where there is one:
    Google has none (CONCEPT 5.5)."""
    if provider is ProviderType.GMAIL:
        return _google_app(settings)
    if provider is ProviderType.MICROSOFT:
        return _microsoft_app(settings)
    return None


def _google_app(settings: Settings) -> App | None:
    client_id = settings.oauth_google_client_id
    secret = settings.oauth_google_secret()
    if not client_id or secret is None:
        return None
    redact.note(secret.get_secret_value())
    return App(
        endpoints=sign_in(ProviderType.GMAIL),
        client_id=client_id,
        client_secret=secret,
    )


def _microsoft_app(settings: Settings) -> App | None:
    own = settings.oauth_microsoft_client_id
    client_id = own or project_client_id(ProviderType.MICROSOFT)
    if not client_id:
        return None
    secret = settings.oauth_microsoft_secret() if own else None
    if secret is not None:
        redact.note(secret.get_secret_value())
    return App(
        endpoints=sign_in(ProviderType.MICROSOFT, settings.oauth_microsoft_tenant),
        client_id=client_id,
        client_secret=secret,
        loopback_only=not own,
    )


# The providers an account signs in with through an app.
SIGNED_IN = (ProviderType.GMAIL, ProviderType.MICROSOFT)


def oauth_apps(settings: Settings) -> dict[ProviderType, App]:
    """The OAuth apps the settings name, one per provider."""
    found = {provider: oauth_app(settings, provider) for provider in SIGNED_IN}
    return {provider: app for provider, app in found.items() if app is not None}


def build_oauth(settings: Settings) -> dict[ProviderType, OAuthClient]:
    """A client for each OAuth app the settings name."""
    return {
        provider: OAuthClient(app, ApiClient())
        for provider, app in oauth_apps(settings).items()
    }


def candidate_client(settings: Settings, provider: ProviderType) -> OAuthClient | None:
    """A client of the app ``settings`` name for ``provider``, for a
    secret to be tried before it is written. None without an app or with
    one that has no secret. The caller closes it."""
    app = oauth_app(settings, provider)
    if app is None or app.client_secret is None:
        return None
    return OAuthClient(app, ApiClient())


# How many states of the settings the OAuth clients keep in mind: a run
# that began before a change still asks with the state it began with.
STATES_KEPT = 4


class OAuthClients(Mapping[ProviderType, OAuthClient]):
    """The client of each provider's OAuth app as the settings of the run
    in progress name it. It reads the state, it is not told: a change made
    beside the service, on the command line, arrives by the store's
    counter. There is one client to an app while the service runs: a run
    still on the state before a change and one on the state after it each
    get theirs, as often as they ask in turn. A client stays open until
    the service stops, so what stays open grows with the apps set since
    the start, not with the questions. Each provider's is built apart: an
    app that cannot be built fails for its own accounts alone. The clients
    of the state it starts with are built at once: a secret file the
    configuration names and the host does not let it read stops the start,
    not the first use."""

    def __init__(self, current: Callable[[], Settings]) -> None:
        self._current = current
        # The latest states asked with, and the clients each names, as far
        # as they were asked for.
        self._states: list[tuple[Settings, dict[ProviderType, OAuthClient | None]]] = []
        self._by_app: dict[App, OAuthClient] = {}
        for provider in SIGNED_IN:
            self._of(provider)

    def _of(self, provider: ProviderType) -> OAuthClient | None:
        settings = self._current()
        clients = self._clients(settings)
        if provider not in clients:
            app = oauth_app(settings, provider)
            clients[provider] = self._client(app) if app is not None else None
        return clients[provider]

    def _clients(self, settings: Settings) -> dict[ProviderType, OAuthClient | None]:
        for seen, clients in self._states:
            if seen is settings:
                return clients
        fresh: dict[ProviderType, OAuthClient | None] = {}
        self._states = [*self._states[1 - STATES_KEPT :], (settings, fresh)]
        return fresh

    def _client(self, app: App) -> OAuthClient:
        client = self._by_app.get(app)
        if client is None:
            client = self._by_app[app] = OAuthClient(app, ApiClient())
        return client

    def __getitem__(self, provider: ProviderType) -> OAuthClient:
        client = self._of(provider)
        if client is None:
            raise KeyError(provider)
        return client

    def __iter__(self) -> Iterator[ProviderType]:
        return iter([provider for provider in SIGNED_IN if self._built(provider)])

    def __len__(self) -> int:
        return len(list(iter(self)))

    def _built(self, provider: ProviderType) -> bool:
        """Whether there is a client for ``provider``: none for one whose
        app cannot be built, which says why where it is asked for."""
        try:
            return self._of(provider) is not None
        except (MailboxServiceError, OSError):
            return False

    async def close(self) -> None:
        clients, self._by_app, self._states = list(self._by_app.values()), {}, []
        for client in clients:
            await client.close()


# The kinds of account that can be connected now, None for every kind.
Offered = Callable[[], frozenset[ProviderType] | None]


def offered_providers(settings: Settings) -> frozenset[ProviderType] | None:
    """The kinds of account the settings let be connected, None for every
    kind."""
    if not settings.providers:
        return None
    return frozenset(ProviderType(name) for name in settings.providers)


def build_discovery(
    settings: Settings,
    fetcher: SafeFetcher,
    activity: ActivityLog | None = None,
    offered: Offered | None = None,
    live: LiveSettings | None = None,
) -> DiscoveryService:
    """``live`` gives the limit a user has and whether ISPDB is asked at
    each discovery, without it the settings hold."""
    with_ispdb = default_sources(fetcher, ispdb=True)
    without = default_sources(fetcher, ispdb=False)

    def sources() -> list[DiscoverySource]:
        now = live.current() if live is not None else settings
        return with_ispdb if now.discovery_ispdb else without

    return DiscoveryService(
        sources,
        probe=probe_server,
        check_host=fetcher.checked_address,
        trusted_hosts=preset_hosts(),
        per_user=(
            (lambda: live.current().discovery_per_minute)
            if live is not None
            else settings.discovery_per_minute
        ),
        activity=activity,
        offered=offered,
    )


def build_connect(
    live: LiveSettings,
    server: AuthorizationServer | None,
    auth: AuthService,
    users: UserRepository,
    activity: ActivityLog,
) -> ConnectService | None:
    """The sign-in and the consent of connected apps, for a server that
    hands them to this service."""
    if not isinstance(server, HandsSignIn):
        return None
    return ConnectService(
        server,
        auth,
        users,
        activity,
        hosts=lambda: live.current().connect_redirect_hosts,
        loopback=lambda: live.current().connect_loopback,
        resources=lambda: live.current().connect_resources,
    )


def webhook_retries(live: LiveSettings) -> Callable[[], Retries]:
    """The attempts and pauses of a webhook delivery as the settings name
    them when a post fails."""

    def now() -> Retries:
        current = live.current()
        return Retries(
            attempts=current.webhook_attempts,
            first_retry=current.webhook_first_retry,
            longest_retry=current.webhook_longest_retry,
        )

    return now
