"""The domain services, for both front ends.

``assembly.web`` puts them on ``app.state.services``, one object with
one attribute per service. A route or page gets a service here, as a
FastAPI dependency or, in a helper, from the request.
"""

from __future__ import annotations

from typing import Annotated, Protocol

from fastapi import Depends, Request

from ..domain.accounts import AccountService, OAuthService
from ..domain.activity import ActivityLog, Audit
from ..domain.auth import AuthService
from ..domain.connect import ConnectService
from ..domain.discovery import DiscoveryService
from ..domain.mailbox import AttachmentLinks, MailboxService
from ..domain.settings import SettingsView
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
from ..domain.webhooks import WebhookService
from ..errors import NotFoundError
from .state import app_services


class Services(Protocol):
    """What the web layer needs of the assembled services."""

    accounts: AccountService
    auth: AuthService
    users: UserService
    roles: RoleService
    zones: ZoneService
    attach_urls: AttachUrlService
    tokens: TokenService
    connections: ConnectionService
    passwords: PasswordService
    factors: SecondFactorService
    totp: TotpService
    passkeys: PasskeyService
    mailbox: MailboxService
    links: AttachmentLinks
    discovery: DiscoveryService
    oauth: OAuthService
    webhooks: WebhookService
    status: StatusService
    recovery: RecoveryKey
    log: ServiceLog
    settings: SettingsView
    audit: Audit
    activity: ActivityLog
    connect: ConnectService | None


def services_of(request: Request) -> Services:
    return app_services(request.app)


def get_accounts(request: Request) -> AccountService:
    return services_of(request).accounts


def get_mailbox(request: Request) -> MailboxService:
    return services_of(request).mailbox


def get_links(request: Request) -> AttachmentLinks:
    return services_of(request).links


def get_discovery(request: Request) -> DiscoveryService:
    return services_of(request).discovery


def get_users(request: Request) -> UserService:
    return services_of(request).users


def get_roles(request: Request) -> RoleService:
    return services_of(request).roles


def get_zones(request: Request) -> ZoneService:
    return services_of(request).zones


def get_attach_urls(request: Request) -> AttachUrlService:
    return services_of(request).attach_urls


def get_tokens(request: Request) -> TokenService:
    return services_of(request).tokens


def get_connections(request: Request) -> ConnectionService:
    return services_of(request).connections


def get_passwords(request: Request) -> PasswordService:
    return services_of(request).passwords


def get_factors(request: Request) -> SecondFactorService:
    return services_of(request).factors


def get_totp(request: Request) -> TotpService:
    return services_of(request).totp


def get_passkeys(request: Request) -> PasskeyService:
    return services_of(request).passkeys


def get_oauth(request: Request) -> OAuthService:
    return services_of(request).oauth


def get_webhooks(request: Request) -> WebhookService:
    return services_of(request).webhooks


def get_auth(request: Request) -> AuthService:
    return services_of(request).auth


def get_status(request: Request) -> StatusService:
    return services_of(request).status


def get_log(request: Request) -> ServiceLog:
    return services_of(request).log


def get_settings_view(request: Request) -> SettingsView:
    return services_of(request).settings


def get_recovery(request: Request) -> RecoveryKey:
    return services_of(request).recovery


def get_connect(request: Request) -> ConnectService:
    """The sign-in and the consent of connected apps. Without an
    authorization server there is none: ``NotFoundError``."""
    service = services_of(request).connect
    if service is None:
        raise NotFoundError("no app connects to this service")
    return service


def get_audit(request: Request) -> Audit:
    return services_of(request).audit


Accounts = Annotated[AccountService, Depends(get_accounts)]
Auth = Annotated[AuthService, Depends(get_auth)]
Discoverer = Annotated[DiscoveryService, Depends(get_discovery)]
Mailbox = Annotated[MailboxService, Depends(get_mailbox)]
Links = Annotated[AttachmentLinks, Depends(get_links)]
Users = Annotated[UserService, Depends(get_users)]
Roles = Annotated[RoleService, Depends(get_roles)]
Zones = Annotated[ZoneService, Depends(get_zones)]
AttachUrls = Annotated[AttachUrlService, Depends(get_attach_urls)]
Tokens = Annotated[TokenService, Depends(get_tokens)]
Connections = Annotated[ConnectionService, Depends(get_connections)]
Passwords = Annotated[PasswordService, Depends(get_passwords)]
Factors = Annotated[SecondFactorService, Depends(get_factors)]
TotpDevices = Annotated[TotpService, Depends(get_totp)]
PasskeyDevices = Annotated[PasskeyService, Depends(get_passkeys)]
OAuth = Annotated[OAuthService, Depends(get_oauth)]
Webhooks = Annotated[WebhookService, Depends(get_webhooks)]
Status = Annotated[StatusService, Depends(get_status)]
Recovery = Annotated[RecoveryKey, Depends(get_recovery)]
Log = Annotated[ServiceLog, Depends(get_log)]
SettingsShown = Annotated[SettingsView, Depends(get_settings_view)]
Activities = Annotated[Audit, Depends(get_audit)]
Connect = Annotated[ConnectService, Depends(get_connect)]
