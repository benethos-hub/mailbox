"""Request and response shapes that exist only at the HTTP boundary,
one module per subject.

The mail types themselves come from ``data.models`` and are served as they
are. What lives here is what only a caller of the API sends or receives.
"""

from __future__ import annotations

from .accounts import (
    AccountCreate,
    AccountUpdate,
    DiscoveryRequest,
    ServerName,
    ServerNameList,
)
from .errors import ErrorDetail, ErrorResponse
from .mail import AttachmentLink, DraftReplacement, LinkRequest
from .oauth import (
    DeviceOAuthStart,
    DeviceOAuthStarted,
    DeviceOAuthState,
)
from .outbox import DraftSendOptions, OutboxEntry, SendRequest
from .settings import ServiceSetting, ServiceSettings, SettingsGroup
from .status import ServiceHealth, ServiceStatus
from .tokens import ConnectionInfo, TokenCreate, TokenCreated, TokenInfo
from .users import (
    Me,
    MeAccount,
    MeConnection,
    PasswordSet,
    PasswordSetResult,
    PermissionCatalogue,
    RoleCreate,
    RoleReplace,
    UserCreate,
    UserInfo,
    UserUpdate,
)

__all__ = [
    "ConnectionInfo",
    "DraftSendOptions",
    "OutboxEntry",
    "SendRequest",
    "AccountCreate",
    "AccountUpdate",
    "ServerName",
    "ServerNameList",
    "AttachmentLink",
    "DeviceOAuthStart",
    "DeviceOAuthStarted",
    "DeviceOAuthState",
    "DiscoveryRequest",
    "DraftReplacement",
    "ErrorDetail",
    "ErrorResponse",
    "LinkRequest",
    "Me",
    "MeConnection",
    "MeAccount",
    "PasswordSet",
    "PasswordSetResult",
    "PermissionCatalogue",
    "RoleCreate",
    "RoleReplace",
    "ServiceHealth",
    "ServiceSetting",
    "ServiceSettings",
    "ServiceStatus",
    "SettingsGroup",
    "TokenCreate",
    "TokenCreated",
    "TokenInfo",
    "UserCreate",
    "UserInfo",
    "UserUpdate",
]
