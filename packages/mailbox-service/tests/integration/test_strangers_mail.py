"""One mail nobody can decode, among others: from the server of the
account through the sync, the index and the lists to the answers of the
API. Anyone can send one, so none may take a list or an account down."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.protocols.pop3 import Pop3Session
from benethos_mailbox_service.data.protocols.smtp import SmtpSession
from benethos_mailbox_service.data.providers import Timing
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.data.providers.pop3 import Pop3Provider

from ..conftest import CHEAP, admin_bearer, create_account, set_master_key
from ..imap_fake import FakeFolder, FakeMailBox, make_message
from ..pop3_fake import FakePop3Server
from ..smtp_fake import FakeSmtpServer

TIMING = Timing(sleep=lambda seconds: None)


def _mail(**changes: bytes) -> bytes:
    """A plain mail with the headers in ``changes`` in place of its own."""
    headers = {
        "From": b"Alice <alice@example.org>",
        "To": b"me@example.com",
        "Subject": b"Odd",
        "Date": b"Thu, 10 Sep 2026 10:00:00 +0000",
        "Message-ID": b"<odd@example.org>",
        "Content-Type": b"text/plain",
    } | {name.replace("_", "-"): value for name, value in changes.items()}
    lines = [name.encode() + b": " + value for name, value in headers.items()]
    return b"\r\n".join([*lines, b"", b"Gr\xfc\xdfe", b""])


MAILS = {
    "subject": _mail(Subject=b"=?utf-8?b?a?="),
    "surrogate": _mail(Subject=b"=?utf-7?q?+2D0-?="),
    "sender": _mail(From=b"=?idna?q?x?= <alice@example.org>"),
    "message id": _mail(Message_ID=b"<\xff\xfe@example.org>"),
    "thread": _mail(In_Reply_To=b"<\xff@example.org>", References=b"<\xff@x>"),
    "body": _mail(Content_Type=b"text/plain; charset=idna"),
    "no charset": _mail(),
    "unknown charset": _mail(Content_Type=b"text/plain; charset=nope"),
    "reply to a quoted name": _mail(Reply_To=b'"a b"@example.org'),
    "long name": _mail(From=b"A" * 300 + b" <alice@example.org>"),
}


YOU = [{"email": "you@example.com"}]
ANSWERS: list[tuple[dict[str, str], list[dict[str, str]]]] = [
    ({"action": "reply"}, []),
    ({"action": "reply_all"}, []),
    ({"action": "forward"}, YOU),
    ({"action": "forward", "forward_as": "attachment"}, YOU),
]


class World:
    """An account with one good mail and one odd one, on one protocol."""

    def __init__(self, kind: ProviderType, odd: bytes, folder: Path) -> None:
        self.box, self.pop = FakeMailBox(), FakePop3Server()
        self.box.folders["Sent"] = FakeFolder(flags=("\\Sent",))
        self.box.add("INBOX", 1, make_message("Good"))
        self.pop.add("uid-1", make_message("Good"))
        self.box.add("INBOX", 2, odd)
        self.pop.add("uid-2", odd)
        self.settings = Settings(storage="sqlite", data_dir=folder, sync_interval=0)
        self.services: Services = build_services(
            self.settings, provider_factory=self._provider, password_hasher=CHEAP
        )
        self.services.vault.initialize()
        self.account = create_account(
            self.services.accounts,
            kind,
            "me@example.com",
            settings={"host": "mail.example.com", "smtp_host": "smtp.example.com"},
            credentials={"password": SecretStr("secret")},
        ).id
        self.api = TestClient(
            create_app(self.settings, self.services),
            headers=admin_bearer(self.services),
            raise_server_exceptions=False,
        )

    def _provider(self, kind: ProviderType, settings: Any, credentials: Any) -> Any:
        smtp: Callable[..., Any] = lambda s: SmtpSession(  # noqa: E731
            s, connection_factory=FakeSmtpServer()
        )
        if kind is ProviderType.POP3:
            return Pop3Provider(
                settings,
                credentials,
                session_factory=lambda s: Pop3Session(s, connection_factory=self.pop),
                smtp_factory=smtp,
                timing=TIMING,
            )
        return ImapProvider(
            settings,
            credentials,
            session_factory=lambda s: ImapSession(s, client_factory=self.box),
            smtp_factory=smtp,
            timing=TIMING,
        )

    def get(self, path: str) -> Any:
        answer = self.api.get(path)
        assert answer.status_code == 200, (path, answer.text)
        return answer.json()


@pytest.mark.parametrize("kind", [ProviderType.IMAP, ProviderType.POP3])
@pytest.mark.parametrize("odd", MAILS)
def test_an_odd_mail_takes_nothing_else_down(
    kind: ProviderType, odd: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_master_key(monkeypatch)
    world = World(kind, MAILS[odd], tmp_path)
    for _ in range(2):
        anyio.run(world.services.sync.sync_account, world.account)
    base = f"/v1/accounts/{world.account}"
    listed = world.get(f"{base}/messages")["items"]
    assert len(listed) == 2
    assert len(world.get("/v1/messages")["items"]) == 2
    if kind is ProviderType.IMAP:
        world.get(f"{base}/threads?folder=inbox")
    for message in listed:
        world.get(f"{base}/messages/{message['id']}")
        for reference, to in ANSWERS:
            sent = world.api.post(
                f"{base}/send",
                json={
                    "text": "Thanks",
                    "reference": {**reference, "message_id": message["id"]},
                    "to": to,
                },
            )
            assert sent.status_code in (200, 400), (odd, reference, sent.text)
            if sent.status_code == 400:
                assert odd == "reply to a quoted name" and not to
