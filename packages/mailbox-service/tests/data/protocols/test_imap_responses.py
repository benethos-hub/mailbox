"""What the service reads from an IMAP FETCH response."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from imapclient.response_parser import parse_fetch_response

from benethos_mailbox_service.data.protocols.imap import FetchedMessage
from benethos_mailbox_service.data.protocols.imap.responses import flags, received
from benethos_mailbox_service.data.providers.imap import mappers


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
