"""The records the client answers with: small, frozen, in the terms of
a caller rather than the fields of the API."""

from __future__ import annotations

from .accounts import Account, Marks, ServerName, ServerNameList, StoredCredential
from .attachments import Attachment, AttachmentLink
from .audit import Activity
from .changes import Change, Changes
from .discovery import (
    Candidate,
    DeviceSignIn,
    DeviceSignInState,
    Discovery,
    Hint,
    MailServer,
    SourceReport,
)
from .factors import Passkey, SecondFactor, TotpDevice
from .folders import Folder
from .health import Health, ServiceHealth
from .me import Me, MeAccount, MeConnection, Sending
from .messages import (
    Address,
    AttachedFile,
    Failed,
    Message,
    MessageSummary,
    NotAnswering,
    Outcome,
    Page,
    Reference,
    SenderCheck,
)
from .paging import Paged
from .rights import Grant, Permissions
from .roles import Role
from .secrets import Secret
from .sending import AttachmentSource, OutboxEntry, OutgoingFile, Recipient, Sent
from .sends import SendRecord
from .settings import ServiceSetting, ServiceSettings, SettingsGroup
from .status import AccountHealth, Status, Worker
from .threads import Thread, ThreadSummary
from .tokens import ConnectedApp, NewToken, Token
from .users import NewPassword, User
from .webhooks import NewWebhook, Webhook, WebhookDetail, WebhookPost, WebhookSecret

__all__ = [
    "Marks",
    "Health",
    "ServiceHealth",
    "Permissions",
    "Worker",
    "Status",
    "AccountHealth",
    "ServiceSettings",
    "SettingsGroup",
    "ServiceSetting",
    "SendRecord",
    "Activity",
    "NewWebhook",
    "WebhookDetail",
    "WebhookPost",
    "Passkey",
    "TotpDevice",
    "SecondFactor",
    "Role",
    "Token",
    "ConnectedApp",
    "NewToken",
    "User",
    "NewPassword",
    "Grant",
    "SourceReport",
    "MailServer",
    "Hint",
    "Discovery",
    "DeviceSignInState",
    "DeviceSignIn",
    "Candidate",
    "StoredCredential",
    "ServerName",
    "ServerNameList",
    "Account",
    "Paged",
    "Thread",
    "ThreadSummary",
    "Address",
    "AttachedFile",
    "AttachmentSource",
    "Attachment",
    "AttachmentLink",
    "Message",
    "MessageSummary",
    "SenderCheck",
    "Reference",
    "Change",
    "Changes",
    "Failed",
    "Folder",
    "Me",
    "MeAccount",
    "MeConnection",
    "NotAnswering",
    "Outcome",
    "OutgoingFile",
    "Page",
    "Recipient",
    "Secret",
    "Sending",
    "Sent",
    "OutboxEntry",
    "Webhook",
    "WebhookSecret",
]
