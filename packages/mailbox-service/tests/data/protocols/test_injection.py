"""What a caller writes cannot become a command of a mail protocol.

Each protocol was read against its specification for what ends a value
or a command. IMAP, POP3 and SMTP are protocols of lines: CR, LF and NUL
end a command, and a quote or a backslash only matters inside an IMAP
quoted string, which the library escapes. Graph's ``$search`` is KQL
inside quotes. JMAP sends JSON, which carries every character as data.
An id set into the path of a request to Graph or Gmail stays one
segment: the client of the providers' APIs refuses a path with an empty
segment, ``.`` or ``..`` before it sends, since those would name
another place once the path is resolved.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from imapclient import literal, testable_imapclient

from benethos_mailbox_service.data.models import MessageFilter
from benethos_mailbox_service.data.protocols import Server
from benethos_mailbox_service.data.protocols.http import ApiClient, path_part
from benethos_mailbox_service.data.protocols.imap import ImapSession, SearchCriteria
from benethos_mailbox_service.data.protocols.pop3 import Pop3Session
from benethos_mailbox_service.data.protocols.smtp import SmtpLogin, SmtpSession
from benethos_mailbox_service.data.protocols.transport import refuse_line_ends
from benethos_mailbox_service.data.providers.jmap import mappers as jmap
from benethos_mailbox_service.data.providers.microsoft import mappers as graph
from benethos_mailbox_service.errors import (
    BadRequestError,
    MailboxServiceError,
    NotFoundError,
)

from ...imap_fake import FakeFolder, FakeMailBox, make_message
from ...smtp_fake import FakeSmtpServer

# What ends a line or a command, and what does not.
ENDS = ["\r\n", "\n", "\r", "\x00"]
HARMLESS = ['"', "'", "\\", "\u2028", "\x85"]
SERVER = Server("mail.example.com", 993, "tls")


class Unreachable:
    """A connection factory that notes each call and connects nowhere."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, server: Any, timeout: float) -> Any:
        self.calls += 1
        raise OSError("not connected in this test")


@pytest.mark.parametrize("end", ENDS)
def test_a_line_end_is_refused(end: str) -> None:
    with pytest.raises(BadRequestError, match="the password must not hold"):
        refuse_line_ends("me", f"secret{end}A1 DELETE INBOX", what="the password")


@pytest.mark.parametrize("value", HARMLESS)
def test_what_ends_no_line_passes(value: str) -> None:
    refuse_line_ends(f"a{value}b", what="it")


@pytest.mark.parametrize("end", ENDS)
def test_an_imap_login_with_a_line_end_never_connects(end: str) -> None:
    factory = Unreachable()
    session = ImapSession(SERVER, client_factory=factory)
    with pytest.raises(BadRequestError):
        session.login("me", f"x{end}A1 LOGOUT")
    with pytest.raises(BadRequestError):
        session.login_oauth(f"me{end}", "token")
    assert factory.calls == 0


@pytest.mark.parametrize("value", HARMLESS)
def test_an_imap_login_with_a_quote_goes_to_the_server(value: str) -> None:
    factory = Unreachable()
    with pytest.raises(MailboxServiceError):
        ImapSession(SERVER, client_factory=factory).login("me", f"x{value}y")
    assert factory.calls == 1


def _folder_commands(session: ImapSession, name: str) -> list[Callable[[], Any]]:
    """Every command of a session that takes a folder name, with ``name``."""
    return [
        lambda: session.select(name),
        lambda: session.select_writable(name),
        lambda: session.folders.folder_state(name),
        lambda: session.folders.create_folder(name),
        lambda: session.folders.rename_folder(name, "New"),
        lambda: session.folders.rename_folder("INBOX", name),
        lambda: session.folders.delete_folder(name),
        lambda: session.messages.move([1], name),
        lambda: session.messages.append(name, b"Subject: x\r\n\r\nx", []),
    ]


@pytest.mark.parametrize("end", ENDS)
def test_an_imap_folder_name_with_a_line_end_never_reaches_the_server(
    end: str, server: FakeMailBox
) -> None:
    session = ImapSession(SERVER, client_factory=server)
    session.login("me", "secret")
    asked = len(server.calls)
    for command in _folder_commands(session, f'INBOX"{end}Z99 DELETE "Important'):
        with pytest.raises(BadRequestError, match="the folder name must not hold"):
            command()
    assert server.calls[asked:] == []


@pytest.mark.parametrize("name", ["Ordner mit Ä", "a/b.c", "100% *wichtig*"])
def test_an_imap_folder_name_without_one_goes_to_the_server(
    name: str, server: FakeMailBox
) -> None:
    session = ImapSession(SERVER, client_factory=server)
    session.login("me", "secret")
    session.folders.create_folder(name)
    session.select(name)
    assert ("create", name) in server.calls
    assert ("select", name, True) in server.calls


@pytest.mark.parametrize("end", ENDS)
def test_a_pop3_login_with_a_line_end_never_connects(end: str) -> None:
    factory = Unreachable()
    session = Pop3Session(SERVER, connection_factory=factory)
    with pytest.raises(BadRequestError):
        session.login(f"me{end}DELE 1", "secret")
    with pytest.raises(BadRequestError):
        session.login("me", f"secret{end}DELE 1")
    assert factory.calls == 0


@pytest.mark.parametrize("bad", [*ENDS, " ", "\t", "\u2028", "\x85"])
def test_an_smtp_address_with_a_break_never_connects(bad: str) -> None:
    fake = FakeSmtpServer()
    session = SmtpSession(SERVER, connection_factory=fake)
    login = SmtpLogin("me@example.com", "secret")
    with pytest.raises(BadRequestError, match="no address"):
        session.send(login, "me@example.com", [f"you{bad}@example.org"], b"x")
    with pytest.raises(BadRequestError, match="no address"):
        session.send(login, f"me@example.com{bad}RCPT TO:<x@y>", ["a@b.c"], b"x")
    assert fake.calls == []


@pytest.mark.parametrize("bad", [*ENDS, "\x01"])
def test_an_xoauth2_login_with_a_control_character_never_logs_in(bad: str) -> None:
    fake = FakeSmtpServer()
    login = SmtpLogin(f"me@example.com{bad}auth=x", "token", auth="xoauth2")
    with pytest.raises(BadRequestError):
        SmtpSession(SERVER, connection_factory=fake).verify(login)


@pytest.mark.parametrize("value", [*HARMLESS, "\r\n", "a' OR from:'x"])
def test_a_graph_search_value_stays_inside_its_phrase(value: str) -> None:
    for field in ("text", "sender", "to", "subject"):
        params, _ = graph.query(MessageFilter.model_construct(**{field: value}))
        search = params["$search"]
        # The outer double quotes, one phrase in single quotes, nothing more.
        assert search.startswith('"') and search.endswith('"')
        assert '"' not in search[1:-1]
        assert search.count("'") == 2
        assert "\\" not in search


@pytest.mark.parametrize("value", [*HARMLESS, *ENDS])
def test_a_jmap_filter_carries_any_value_as_data(value: str) -> None:
    text = f"a{value}b"
    sent = json.loads(
        json.dumps(jmap.query_filter("m1", MessageFilter.model_construct(text=text)))
    )
    assert sent["conditions"] == [{"inMailbox": "m1"}, {"text": text}]


# --- a search


@pytest.fixture
def box() -> FakeMailBox:
    box = FakeMailBox()
    box.folders = {"INBOX": FakeFolder()}
    box.add(
        "INBOX",
        1,
        make_message(
            "Rechnung September",
            sender="Steuerbüro Berg <kanzlei@example.com>",
            date=datetime(2026, 9, 3, 9, 0, tzinfo=UTC),
            attachments=[("rechnung.pdf", "application/pdf", b"%PDF")],
        ),
        flags=("\\Seen", "\\Flagged"),
    )
    box.add(
        "INBOX",
        2,
        make_message(
            "Termin",
            to="team@example.com",
            date=datetime(2026, 9, 10, 9, 0, tzinfo=UTC),
        ),
    )
    box.add(
        "INBOX",
        3,
        make_message("Rechnung Oktober", date=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)),
    )
    return box


def test_the_session_refuses_a_line_break_in_a_search(box: FakeMailBox) -> None:
    """IMAPClient quotes search text but keeps CR and LF, which would end the
    command and start one of the caller's choosing."""
    session = ImapSession(Server("imap.example.com", 993, "tls"), client_factory=box)
    session.login("me@example.com", "secret")
    session.select("INBOX")
    for field in ("text", "sender", "to", "subject"):
        with pytest.raises(BadRequestError, match="control characters"):
            session.messages.search(SearchCriteria(**{field: "a\r\nX1 DELETE INBOX"}))
    assert not [c for c in box.calls if c[0] == "search"]


# What would end or shape a command as a bare atom, and a plain word.
SPECIAL = ["{2}", "{2", "(", ")", "50%", "*", "a]b", "plain"]
TEXT_FIELDS = {"text": "TEXT", "sender": "FROM", "to": "TO", "subject": "SUBJECT"}


@pytest.mark.parametrize("value", SPECIAL)
def test_a_search_text_reaches_the_client_as_a_literal(
    value: str, box: FakeMailBox
) -> None:
    """A literal carries its bytes as data: the library sends a plain string
    bare unless it holds a space, a quote or a backslash."""
    session = ImapSession(Server("imap.example.com", 993, "tls"), client_factory=box)
    session.login("me@example.com", "secret")
    session.select("INBOX")
    for field, key in TEXT_FIELDS.items():
        session.messages.search(SearchCriteria(**{field: value}))
        [words] = [c[1] for c in box.calls if c[0] == "search"][-1:]
        assert words[0] == key
        assert type(words[1]) is literal and words[1] == value.encode()


def _wire() -> tuple[ImapSession, Any]:
    """A session over the real IMAPClient with its own test double in place
    of the connection, so the bytes of a command can be read."""
    client = testable_imapclient.TestableIMAPClient()
    imap = client._imap
    imap.login.return_value = ("OK", [b"Logged in"])
    imap.select.return_value = ("OK", [b"1"])
    imap.untagged_responses = {"UIDVALIDITY": [b"1"]}
    imap._get_response.return_value = None
    imap._command_complete.return_value = ("OK", [b"done"])
    imap._untagged_response.return_value = ("OK", [b"1"])
    session = ImapSession(SERVER, client_factory=lambda s, t: client)
    session.login("me", "secret")
    session.select("INBOX")
    imap.sent = b""
    return session, imap


def test_a_search_text_goes_on_the_wire_with_its_length() -> None:
    session, imap = _wire()
    session.messages.search(SearchCriteria(subject="{2}", sender="a]b"))
    assert imap.sent == b"tag UID SEARCH FROM {3}\r\na]b SUBJECT {3}\r\n{2}\r\n"
    imap.sent = b""
    session.messages.search(SearchCriteria(text="Ärger (x)"))
    assert imap.sent == (
        b"tag UID SEARCH CHARSET UTF-8 TEXT {10}\r\n\xc3\x84rger (x)\r\n"
    )


@pytest.mark.parametrize("header", ["{9}", "<a(b@example.org>", "<x@example.org>"])
def test_a_message_id_reaches_the_client_as_a_literal(
    header: str, box: FakeMailBox
) -> None:
    """The Message-ID travels as data like a search text."""
    session = ImapSession(Server("imap.example.com", 993, "tls"), client_factory=box)
    session.login("me@example.com", "secret")
    session.select("INBOX")
    session.messages.search_message_id(header)
    [words] = [c[1] for c in box.calls if c[0] == "search"]
    assert words[:2] == ("HEADER", "Message-ID")
    assert type(words[2]) is literal and words[2] == header.encode()


def test_a_message_id_goes_on_the_wire_with_its_length() -> None:
    session, imap = _wire()
    session.messages.search_message_id("{9}")
    assert imap.sent == b"tag UID SEARCH HEADER Message-ID {3}\r\n{9}\r\n"


def test_a_search_with_a_brace_finds_its_message(box: FakeMailBox) -> None:
    box.add("INBOX", 4, make_message("Angebot {2} (Kopie) 50%"))
    session = ImapSession(Server("imap.example.com", 993, "tls"), client_factory=box)
    session.login("me@example.com", "secret")
    session.select("INBOX")
    for value in ("{2}", "(Kopie)", "50%"):
        assert session.messages.search(SearchCriteria(subject=value)) == [4]


def _api(seen: list[httpx.Request]) -> ApiClient:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    return ApiClient(transport=httpx.MockTransport(answer))


@pytest.mark.parametrize("value", ["", ".", ".."])
async def test_a_path_segment_that_leaves_its_place_is_never_sent(value: str) -> None:
    seen: list[httpx.Request] = []
    url = f"https://graph.example/v1.0/me/messages/{path_part(value)}"
    with pytest.raises(NotFoundError) as raised:
        await _api(seen).request("GET", url)
    assert seen == []
    # The text names neither the address nor the id.
    assert "/me/messages" not in raised.value.message


@pytest.mark.parametrize(
    ("value", "sent"), [("%2e%2e", "%252e%252e"), ("a/b", "a%2Fb")]
)
async def test_a_quoted_dot_or_slash_stays_in_its_segment(
    value: str, sent: str
) -> None:
    seen: list[httpx.Request] = []
    url = f"https://graph.example/v1.0/me/messages/{path_part(value)}"
    await _api(seen).request("GET", url)
    assert seen[0].url.raw_path.decode() == f"/v1.0/me/messages/{sent}"


def test_an_imap_append_of_a_message_with_a_nul_never_reaches_the_client(
    box: FakeMailBox,
) -> None:
    """IMAPClient raises a ValueError of its own for a NUL in a literal."""
    session = ImapSession(Server("imap.example.com", 993, "tls"), client_factory=box)
    session.login("me@example.com", "secret")
    with pytest.raises(BadRequestError, match="NUL"):
        session.messages.append("INBOX", b"Subject: x\r\n\r\na\x00b\r\n", [])
    assert not [c for c in box.calls if c[0] == "append"]


def test_an_smtp_send_of_a_message_with_a_nul_never_connects() -> None:
    fake = FakeSmtpServer()
    session = SmtpSession(SERVER, connection_factory=fake)
    login = SmtpLogin("me@example.com", "secret")
    with pytest.raises(BadRequestError, match="NUL"):
        session.send(login, "me@example.com", ["a@example.org"], b"a\x00b")
    assert fake.calls == []
