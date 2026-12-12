"""A Message-ID in a Gmail search: looked for only where the search can
take it as it is."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.errors import NotSupportedError

from ...gmail_fake import FakeGmail
from .gmail_adapter import adapter


def _searches(gmail: FakeGmail) -> list[str]:
    """The search queries the fake received, in order."""
    return [r.url.params["q"] for r in gmail.requests if "q" in r.url.params]


async def test_a_sent_mail_is_found_by_its_message_id(gmail: FakeGmail) -> None:
    gmail.add_message(labels=("SENT",), message_id="<a.b+c@example.org>")
    provider = adapter(gmail)
    assert await provider.find_sent("<a.b+c@example.org>") is True
    assert await provider.find_sent("<other@example.org>") is False
    assert _searches(gmail) == [
        "rfc822msgid:a.b+c@example.org in:sent",
        "rfc822msgid:other@example.org in:sent",
    ]


@pytest.mark.parametrize(
    "message_id",
    ["<>", "", "<in:sent>", "<a b@example.org>", '<"x"@example.org>', "<{a}@x>"],
)
async def test_a_message_id_a_search_cannot_take_is_not_looked_for(
    gmail: FakeGmail, message_id: str
) -> None:
    """Neither yes nor no would be true: the outbox ends such a send as
    unknown and never sends it twice."""
    with pytest.raises(NotSupportedError):
        await adapter(gmail).find_sent(message_id)
    assert _searches(gmail) == []


async def test_a_reply_to_an_odd_message_id_starts_a_thread(gmail: FakeGmail) -> None:
    gmail.add_message(subject="Plan", message_id="<plan@example.com>")
    reply = (
        b"From: me@gmail.example\r\nTo: alice@example.com\r\nSubject: Re: Plan\r\n"
        b"In-Reply-To: <plan in:anywhere@example.com>\r\n\r\nYes"
    )
    await adapter(gmail).send(reply, "me@gmail.example", ["alice@example.com"])
    assert [q for q in _searches(gmail) if "rfc822msgid" in q] == []
