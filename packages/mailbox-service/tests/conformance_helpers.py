"""Every kind of mailbox through its fake, built alike: the adapter on its
own, and an account of it in the real services. The conformance suites
run the same expectations over all of them (docs/mailbox-service/UNIFORM.md section 7).

Each mailbox has an inbox, a sent folder, drafts and a trash where its
provider keeps them, and IMAP and POP3 send through a fake SMTP server.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.mail import convert, parse
from benethos_mailbox_service.data.models import (
    Folder,
    FolderRole,
    Message,
    ProviderType,
)
from benethos_mailbox_service.data.protocols.http import ApiClient, ServerClient
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.protocols.oauth import App, OAuthClient
from benethos_mailbox_service.data.protocols.pop3 import Pop3Session
from benethos_mailbox_service.data.protocols.smtp import SmtpSession
from benethos_mailbox_service.data.providers import (
    CredentialReader,
    ProviderSettings,
    Reads,
    Timing,
    TokenSource,
    sign_in,
)
from benethos_mailbox_service.data.providers.gmail import GmailProvider
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.data.providers.jmap import JmapProvider
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.data.providers.microsoft import MicrosoftProvider
from benethos_mailbox_service.data.providers.pop3 import Pop3Provider

from .conftest import create_account, set_master_key
from .gmail_fake import TOKEN as GMAIL_TOKEN
from .gmail_fake import FakeGmail
from .graph_fake import TOKEN as GRAPH_TOKEN
from .graph_fake import FakeGraph
from .imap_fake import FakeFolder, FakeMailBox
from .jmap_fake import HOST, PASSWORD, USER, FakeJmap
from .oauth_fake import Tokens
from .pop3_fake import FakePop3Server
from .smtp_fake import FakeSmtpServer

KINDS = ("memory", "imap", "pop3", "jmap", "gmail", "microsoft")
ADDRESS = "me@example.org"
SMTP = {"smtp_host": "smtp.example.com", "smtp_port": "587"}
# The name the receiving server of an IMAP, POP3 or JMAP box writes.
OWN_SERVER = "mx.example.org"


@dataclass
class Box:
    """One mailbox: its fake, a way to make an adapter on it, and a way to
    put a mail into its inbox as if it arrived."""

    kind: str
    provider: ProviderType
    fake: Any
    make: Callable[[], Reads]
    put: Callable[[bytes], None]
    settings: dict[str, str] = field(default_factory=dict)
    smtp: FakeSmtpServer | None = None
    # The name its receiving server writes in Authentication-Results,
    # which the adapter trusts. None where the adapter reads none.
    authserv_id: str | None = None


def _in_utc(value: datetime) -> datetime | None:
    """``value`` in UTC, or None where UTC cannot write it."""
    try:
        return value.astimezone(UTC)
    except OverflowError:
        return None


def mail(
    subject: str,
    text: str = "Hello",
    file: bytes | None = None,
    headers: Sequence[tuple[str, str]] = (),
    sender: str = "Alice <alice@example.com>",
    date: str = "Tue, 01 Sep 2026 10:00:00 +0000",
) -> bytes:
    """A mail to the mailbox, with a file where ``file`` is given, and
    ``headers`` on top, a name as often as it is given."""
    found = EmailMessage()
    for name, value in headers:
        found[name] = value
    found["From"] = sender
    found["To"] = ADDRESS
    found["Subject"] = subject
    found["Date"] = date
    found["Message-ID"] = f"<{subject.replace(' ', '.')}@example.com>"
    found.set_content(text)
    if file is not None:
        found.add_attachment(file, "application", "pdf", filename="offer.pdf")
    return found.as_bytes()


def inline_only(subject: str) -> bytes:
    """A mail whose one part beside its text is an image its HTML shows,
    all in a multipart/mixed: the header alone would guess a file."""
    found = EmailMessage()
    found["Subject"] = subject
    found["Message-ID"] = f"<{subject}@example.com>"
    found.set_content("Hello")
    found.add_alternative('<p><img src="cid:logo@example.com"></p>', subtype="html")
    html = found.get_payload()[1]
    html.add_related(b"\x89PNG", "image", "png", cid="<logo@example.com>")
    found.make_mixed()
    return found.as_bytes()


def file_alone(subject: str) -> bytes:
    """A mail that is one PDF and nothing else: no multipart/mixed."""
    found = EmailMessage()
    found["Subject"] = subject
    found["Message-ID"] = f"<{subject}@example.com>"
    found.set_content(
        b"%PDF", "application", "pdf", disposition="attachment", filename="a.pdf"
    )
    return found.as_bytes()


def box(kind: str, smtp: bool = True, named: bool = True) -> Box:
    """A mailbox of ``kind``. Without ``smtp``, IMAP and POP3 name no SMTP
    server. Without ``named``, IMAP, POP3 and JMAP name no receiving
    server."""
    found = _BOXES[kind]()
    if not smtp:
        for name in SMTP:
            found.settings.pop(name, None)
    if not named and "authserv_id" in found.settings:
        del found.settings["authserv_id"]
        found.authserv_id = None
    return found


# --- each kind ------------------------------------------------------------------------


def _memory() -> Box:
    adapter = MemoryProvider(
        folders=[
            Folder(id="inbox", name="Inbox", role=FolderRole.INBOX),
            Folder(id="sent", name="Sent", role=FolderRole.SENT),
            Folder(id="drafts", name="Drafts", role=FolderRole.DRAFTS),
            Folder(id="trash", name="Trash", role=FolderRole.TRASH),
        ]
    )
    numbers = itertools.count(1)

    def put(raw: bytes) -> None:
        parsed = parse.ParsedMessage(raw)
        message_id = f"m{next(numbers)}"
        # It lists what it holds as it stands, the newest first.
        adapter.messages.insert(
            0,
            Message.model_validate(
                {
                    "id": message_id,
                    "folder_ids": ["inbox"],
                    "unread": True,
                    **convert.summary_fields(parsed),
                    **convert.message_fields(parsed),
                }
            ),
        )
        adapter.raws[message_id] = raw
        for index, part in enumerate(parsed.attachments):
            key = (message_id, convert.attachment_id(index))
            adapter.attachment_data[key] = part.payload

    return Box("memory", ProviderType.MEMORY, adapter, lambda: adapter, put)


def _imap() -> Box:
    server = FakeMailBox()
    server.folders = {
        "INBOX": FakeFolder(uidvalidity=7),
        "Sent": FakeFolder(flags=("\\HasNoChildren", "\\Sent")),
        "Drafts": FakeFolder(flags=("\\HasNoChildren", "\\Drafts")),
        "Trash": FakeFolder(flags=("\\HasNoChildren", "\\Trash")),
    }
    smtp = FakeSmtpServer()
    settings = {
        "host": "imap.example.com",
        "username": ADDRESS,
        "authserv_id": OWN_SERVER,
        **SMTP,
    }
    uids = itertools.count(1)

    def make() -> Reads:
        return ImapProvider(
            settings,
            lambda field: SecretStr("secret"),
            session_factory=lambda s: ImapSession(s, client_factory=server),
            smtp_factory=lambda s: SmtpSession(s, connection_factory=smtp),
            timing=Timing(sleep=lambda seconds: None),
        )

    return Box(
        "imap",
        ProviderType.IMAP,
        server,
        make,
        lambda raw: server.add("INBOX", next(uids), raw),
        settings,
        smtp,
        OWN_SERVER,
    )


def _pop3() -> Box:
    server = FakePop3Server()
    smtp = FakeSmtpServer()
    settings = {
        "host": "pop.example.com",
        "username": ADDRESS,
        "authserv_id": OWN_SERVER,
        **SMTP,
    }
    uids = itertools.count(1)

    def make() -> Reads:
        return Pop3Provider(
            settings,
            lambda field: SecretStr("secret"),
            session_factory=lambda s: Pop3Session(s, connection_factory=server),
            smtp_factory=lambda s: SmtpSession(s, connection_factory=smtp),
            timing=Timing(sleep=lambda seconds: None),
        )

    return Box(
        "pop3",
        ProviderType.POP3,
        server,
        make,
        lambda raw: server.add(f"uid-{next(uids)}", raw),
        settings,
        smtp,
        OWN_SERVER,
    )


def _jmap() -> Box:
    server = FakeJmap()
    settings = {"host": HOST, "username": USER, "authserv_id": OWN_SERVER}

    def make() -> Reads:
        return JmapProvider(
            settings,
            lambda field: SecretStr(PASSWORD),
            http=ServerClient(transport=httpx.MockTransport(server)),
        )

    return Box(
        "jmap",
        ProviderType.JMAP,
        server,
        make,
        lambda raw: server.add_email(raw) and None,
        settings,
        authserv_id=OWN_SERVER,
    )


def _gmail() -> Box:
    server = FakeGmail()

    def make() -> Reads:
        return GmailProvider(
            Tokens(GMAIL_TOKEN), ApiClient(transport=httpx.MockTransport(server))
        )

    return Box(
        "gmail",
        ProviderType.GMAIL,
        server,
        make,
        lambda raw: server.add_message(raw=raw) and None,
        authserv_id="mx.google.com",
    )


def _microsoft() -> Box:
    server = FakeGraph()

    def put(raw: bytes) -> None:
        parsed = parse.ParsedMessage(raw)
        sender = parsed.sender
        server.add_message(
            raw=raw,
            subject=parsed.subject,
            # Graph names one sender, the first of the From header.
            **{"from": {"emailAddress": {"address": sender.email}}} if sender else {},
            # Graph counts no inline part as an attachment.
            hasAttachments=any(a.attached for a in parsed.attachments),
            internetMessageId=parsed.message_id,
            # Graph writes every time in UTC, and no time UTC cannot write.
            **{"sentDateTime": f"{_in_utc(parsed.date):%Y-%m-%dT%H:%M:%SZ}"}
            if parsed.date and _in_utc(parsed.date)
            else {},
            internetMessageHeaders=[
                {"name": name, "value": value}
                for name in ("From", "Authentication-Results")
                for value in parsed.all_headers(name)
            ],
        )

    def make() -> Reads:
        return MicrosoftProvider(
            Tokens(GRAPH_TOKEN), ApiClient(transport=httpx.MockTransport(server))
        )

    return Box(
        "microsoft",
        ProviderType.MICROSOFT,
        server,
        make,
        put,
        authserv_id="mx.microsoft.com",
    )


_BOXES: dict[str, Callable[[], Box]] = {
    "memory": _memory,
    "imap": _imap,
    "pop3": _pop3,
    "jmap": _jmap,
    "gmail": _gmail,
    "microsoft": _microsoft,
}


# --- an account of it in the real services --------------------------------------------


def services_of(found: Box, monkeypatch: pytest.MonkeyPatch) -> tuple[Services, str]:
    """The real services with one account of ``found``, and its id. The
    adapter of every account is one on the fake."""
    set_master_key(monkeypatch)

    def factory(
        kind: ProviderType,
        settings: ProviderSettings,
        credentials: CredentialReader,
        /,
        *,
        tokens: TokenSource | None = None,
    ) -> Reads:
        return found.make()

    oauth = {
        kind: OAuthClient(
            App(sign_in(kind), "client-1", SecretStr("secret")),
            ApiClient(transport=httpx.MockTransport(_token_endpoint)),
        )
        for kind in (ProviderType.GMAIL, ProviderType.MICROSOFT)
    }
    services = build_services(
        Settings(storage="memory"), provider_factory=factory, oauth_clients=oauth
    )
    services.vault.initialize()
    if found.provider in oauth:
        return services, _signed_in(services, found.provider)
    account = create_account(
        services.accounts,
        found.provider,
        ADDRESS,
        settings=found.settings,
        credentials={"password": SecretStr("secret")},
    )
    return services, account.id


def _token_endpoint(request: httpx.Request) -> httpx.Response:
    """Google's and Microsoft's token endpoints, Gmail's profile and Graph's
    ``/me``: each names the account's address."""
    host = urlsplit(str(request.url)).netloc
    if host == "graph.microsoft.com":
        return httpx.Response(200, json={"mail": ADDRESS})
    if host == "gmail.googleapis.com":
        return httpx.Response(200, json={"emailAddress": ADDRESS, "historyId": "1"})
    return httpx.Response(
        200,
        json={
            "access_token": "at-1",
            "refresh_token": "rt-1",
            "expires_in": 3600,
        },
    )


def _signed_in(services: Services, kind: ProviderType) -> str:
    """An account of ``kind`` connected as a person would, through the
    sign-in the admin starts."""
    from .conftest import admin_bearer

    bearer = admin_bearer(services)["Authorization"].removeprefix("Bearer ")
    caller = services.auth.authenticate(bearer)
    url = services.oauth.start(caller, kind, "http://testserver/ui/oauth/callback")
    state = parse_qs(urlsplit(url).query)["state"][0]
    account = anyio.run(lambda: services.oauth.finish(caller, kind, state, "code"))
    return account.id
