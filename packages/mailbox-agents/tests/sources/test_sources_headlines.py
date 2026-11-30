"""Subject and sender of messages for a review, from the mailbox
service behind sources/mailbox.py, mocked: one message, and many in a
request per account and per hundred."""

from __future__ import annotations

import json

import pytest

from benethos_mailbox_agents.errors import MailboxRefusedError, MailboxUnavailableError
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox

from ..agents_fake import ACCOUNT, FakeService, wire_message

REF = MessageRef(account_id=ACCOUNT, message_id="m1")


async def test_a_headline_asks_for_no_folders(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    """A review shows subject and sender alone: the list of the folders,
    which a service paces like any request, is not asked for."""
    fake_service.add(wire_message("m1", folder_ids=["inv-hosting"], sender="a@b.test"))

    found = await mailbox.headline(REF)

    assert (found.subject, found.sender and found.sender.email) == ("Hello", "a@b.test")
    assert not [r for r in fake_service.requests if r.url.path.endswith("/folders")]


def summary_requests(fake_service: FakeService) -> list[tuple[str, int]]:
    """The reads of summaries sent: the account and the number of ids."""
    return [
        (r.url.path.split("/")[3], len(json.loads(r.content)["ids"]))
        for r in fake_service.requests
        if r.url.path.endswith("/messages/summaries")
    ]


async def test_headlines_of_two_accounts_are_two_requests(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    fake_service.add(wire_message("m1", subject="One", sender="a@b.test"))
    fake_service.add(wire_message("m2", account_id="acc2", subject="Two"))
    other = MessageRef(account_id="acc2", message_id="m2")
    gone = MessageRef(account_id=ACCOUNT, message_id="gone")

    found = await mailbox.headlines([REF, other, gone])

    assert set(found) == {REF, other}
    assert found[REF].subject == "One"
    assert found[REF].sender is not None and found[REF].sender.email == "a@b.test"
    assert found[other].subject == "Two"
    assert summary_requests(fake_service) == [(ACCOUNT, 2), ("acc2", 1)]


async def test_headlines_ask_for_a_hundred_at_most(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    refs = [MessageRef(account_id=ACCOUNT, message_id=f"m{n}") for n in range(150)]
    for ref in refs:
        fake_service.add(wire_message(ref.message_id), change=None)

    found = await mailbox.headlines(refs)

    assert len(found) == 150
    assert summary_requests(fake_service) == [(ACCOUNT, 100), (ACCOUNT, 50)]


@pytest.mark.parametrize(
    ("answer", "raised"),
    [
        ((403, "forbidden"), MailboxRefusedError),
        ((503, "service_unavailable"), MailboxUnavailableError),
    ],
)
async def test_headlines_raise_a_refusal_as_any_call(
    fake_service: FakeService,
    mailbox: Mailbox,
    answer: tuple[int, str],
    raised: type[Exception],
) -> None:
    fake_service.refusal = answer
    with pytest.raises(raised):
        await mailbox.headlines([REF])
