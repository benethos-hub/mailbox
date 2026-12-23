"""What the service reads from an IMAP FETCH response."""

from __future__ import annotations

import imaplib
from datetime import UTC, datetime
from typing import Any

import pytest
from imapclient.response_parser import parse_fetch_response

from benethos_mailbox_service.data.protocols.imap import (
    FetchedMessage,
    ImapSession,
    Server,
)
from benethos_mailbox_service.data.protocols.imap.responses import (
    flags,
    received,
    structure,
    translated,
)
from benethos_mailbox_service.data.providers.imap import mappers
from benethos_mailbox_service.errors import ProviderError, Refusal


@pytest.mark.parametrize(
    ("stamp", "expected"),
    [
        (b"15-Jul-2026 10:00:00 +0200", datetime(2026, 7, 15, 8, 0, tzinfo=UTC)),
        (b"15-Dec-2026 10:00:00 +0100", datetime(2026, 12, 15, 9, 0, tzinfo=UTC)),
    ],
)
def test_received_is_the_internal_date_on_either_side_of_a_clock_change(
    stamp: bytes, expected: datetime
) -> None:
    """As the client parses it, with times kept in their own zone."""
    raw = [b'1 (UID 7 INTERNALDATE "' + stamp + b'")']
    data = parse_fetch_response(raw, False, True)[7]
    assert received(data) == expected


def test_an_internal_date_without_a_zone_counts_as_local_time() -> None:
    wall = datetime(2026, 7, 15, 10, 0)
    assert received({b"INTERNALDATE": wall}) == wall.astimezone()


def test_no_internal_date_is_no_time() -> None:
    assert received({}) is None


def test_a_keyword_of_digits_and_one_named_nil_are_keywords() -> None:
    """The library reads the first as a number, the second as nothing."""
    raw = [b"1 (UID 7 FLAGS (\\Seen 2024 007 NIL 12a))"]
    found = flags(parse_fetch_response(raw, False, True)[7])
    assert found == ("\\Seen", "2024", "007", "NIL", "12a")
    message = FetchedMessage(7, found, b"Subject: Hi\r\n\r\n")
    summary = mappers.summary(message, "INBOX", 1, None)
    assert summary.keywords == ["007", "12a", "2024", "NIL"]
    assert not summary.unread


@pytest.mark.parametrize(
    "body",
    [
        b'("TEXT")',
        b'("TEXT" "PLAIN" NIL)',
        b'("APPLICATION" "PDF" NIL NIL NIL "BASE64" 9 NIL ("ATTACHMENT") NIL)',
    ],
)
def test_a_structure_cut_short_tells_nothing_of_the_parts(body: bytes) -> None:
    raw = [b"1 (UID 7 BODYSTRUCTURE " + body + b")"]
    assert structure(parse_fetch_response(raw, False, True)[7]) is None


def test_a_structure_nested_beyond_reading_leaves_the_list() -> None:
    """The library reads none of an answer that holds one, the mails
    beside it included."""
    deep = b'("TEXT" "PLAIN" NIL NIL NIL "7BIT" 1 1)'
    for _ in range(3000):
        deep = b"(" + deep + b' "MIXED")'
    head = b"BODY[HEADER]<0> {13}"
    asked: list[list[str]] = []

    class Client:
        def fetch(self, uids: list[int], items: list[str]) -> Any:
            asked.append(items)
            raw: list[Any] = []
            for uid in uids:
                shape = deep if uid == 7 else b"NIL"
                extra = b" BODYSTRUCTURE " + shape if "BODYSTRUCTURE" in items else b""
                raw.append(
                    (b"%d (UID %d%s " % (uid, uid, extra) + head, b"Subject: x\r\n\r")
                )
                raw.append(b")")
            return parse_fetch_response(raw, False, True)

    session = ImapSession(Server("imap.example.org", 993, "tls"))
    session._client = Client()
    found = session.messages.fetch_headers([7, 8])
    assert [m.uid for m in found] == ["7", "8"]
    assert [m.subject for m in found] == ["x", "x"]
    assert len(asked) == 2 and "BODYSTRUCTURE" not in asked[1]


@pytest.mark.parametrize(
    ("words", "refusal"),
    [
        ("create failed: [CANNOT] Mailbox name is not allowed", Refusal("CANNOT")),
        ("rename failed: [alreadyexists] taken", Refusal("ALREADYEXISTS")),
        ("create failed: [BADCHARSET (UTF-8)] no", Refusal("BADCHARSET")),
        ("create failed: Mailbox name is too long.", Refusal(None)),
        # The library itself, not the server.
        ("unexpected response: [CANNOT]", None),
    ],
)
def test_a_refusal_carries_the_code_the_server_named(
    words: str, refusal: Refusal | None
) -> None:
    def answers() -> None:
        with translated():
            raise imaplib.IMAP4.error(words)

    with pytest.raises(ProviderError) as raised:
        answers()
    assert raised.value.refusal == refusal and words in raised.value.message
