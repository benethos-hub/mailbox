"""The wire, one library each: ``imap`` (IMAPClient), ``smtp`` (smtplib),
``http`` (httpx), ``oauth`` (OAuth 2.0 over ``http``), ``pop3``
(poplib), ``jmap`` (JMAP over ``http``). ``imap``, ``http``, ``oauth``
and ``jmap`` are packages, one module per part. ``transport`` holds TLS, the
timeouts and the failures below every library. ``wire`` reads the JSON
a server sends into shapes, for the protocols here and the adapters.
``steps`` bounds a step of a library that blocks.

Each module speaks its protocol and nothing else: no ids, no folders of the
API, no decisions. Library errors leave it as ``MailboxServiceError``. It
imports nothing of ``providers``: the adapters there build on it, and
``discovery`` reads HTTP and JMAP through it.
"""

from __future__ import annotations

from . import jmap, wire
from .http import (
    Answer,
    Answered,
    ApiClient,
    BesideClient,
    HostCheck,
    Lookup,
    Params,
    Resolve,
    SafeFetcher,
    ServerClient,
    WebhookPoster,
    host_addresses,
    host_addresses_now,
    is_public_address,
    is_receiver_address,
    of_a_send,
    path_part,
    refuse_dot_segments,
    refused,
    standard_refusals,
)
from .imap import (
    DEFAULT_PORTS as IMAP_PORTS,
)
from .imap import (
    FetchedMessage,
    ImapSession,
    RawFolder,
    SearchCriteria,
)
from .jmap import DEFAULT_PATH as JMAP_PATH
from .jmap import DEFAULT_PORT as JMAP_PORT
from .oauth import (
    App,
    DeviceCode,
    Endpoints,
    OAuthClient,
    Profile,
    RefreshingTokens,
    Tokens,
    Waiting,
    authorize_url,
    new_pkce,
)
from .pop3 import (
    DEFAULT_PORTS as POP3_PORTS,
)
from .pop3 import Pop3Session
from .smtp import (
    DEFAULT_PORTS as SMTP_PORTS,
)
from .smtp import (
    SmtpLogin,
    SmtpSession,
)
from .steps import bounded, step_over
from .transport import (
    Pick,
    Server,
)

__all__ = [
    "Answer",
    "Answered",
    "ApiClient",
    "App",
    "BesideClient",
    "DeviceCode",
    "Endpoints",
    "FetchedMessage",
    "HostCheck",
    "IMAP_PORTS",
    "ImapSession",
    "Lookup",
    "Params",
    "OAuthClient",
    "POP3_PORTS",
    "Pick",
    "Pop3Session",
    "Profile",
    "RawFolder",
    "RefreshingTokens",
    "Resolve",
    "SMTP_PORTS",
    "SafeFetcher",
    "ServerClient",
    "SearchCriteria",
    "Server",
    "SmtpLogin",
    "SmtpSession",
    "Tokens",
    "Waiting",
    "WebhookPoster",
    "authorize_url",
    "bounded",
    "host_addresses",
    "host_addresses_now",
    "refuse_dot_segments",
    "is_public_address",
    "is_receiver_address",
    "jmap",
    "new_pkce",
    "path_part",
    "of_a_send",
    "refused",
    "standard_refusals",
    "step_over",
    "wire",
    "JMAP_PATH",
    "JMAP_PORT",
]
