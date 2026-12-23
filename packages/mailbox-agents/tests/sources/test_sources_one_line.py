"""What is one line by its nature, a subject, a name and a file name, is
one in a record, whatever the sender put into it. So no line of a prompt
is the sender's to write."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from benethos_mailbox_agents.agents.awaiting_reply import schema as awaiting_reply
from benethos_mailbox_agents.agents.categorization import schema as categorization
from benethos_mailbox_agents.agents.inquiries import schema as inquiries
from benethos_mailbox_agents.agents.summarizing import schema as summarizing
from benethos_mailbox_agents.records import MailMessage, MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox

from ..agents_fake import ACCOUNT, FakeService, wire_message

REF = MessageRef(account_id=ACCOUNT, message_id="m1")
RENDERS: list[Callable[[MailMessage], str]] = [
    awaiting_reply.render,
    categorization.render,
    inquiries.render,
    summarizing.render,
]


async def _read(service: FakeService, mailbox: Mailbox, **values: Any) -> MailMessage:
    wire = {"subject": "Re New", "sender_name": "Ann Example", "filename": "a b.pdf"}
    wire |= values
    file = {"filename": wire.pop("filename"), "content_type": "application/pdf"}
    service.add(wire_message("m1", attachments=[file], text="Hello.\n\nBye.", **wire))
    return await mailbox.message(REF)


@pytest.mark.parametrize(
    ("subject", "one"),
    [
        # As the service reads =?utf-8?q?Re=0A=0ANew?=, and a folded header.
        ("Re\n\nNew", "Re New"),
        ("Re\r\n  New", "Re   New"),
        ("Re\u2028\x00New", "Re New"),
        (None, None),
    ],
    ids=["encoded", "folded", "separator", "none"],
)
async def test_a_subject_is_one_line(
    fake_service: FakeService, mailbox: Mailbox, subject: str | None, one: str | None
) -> None:
    found = await _read(fake_service, mailbox, subject=subject)
    [headline] = (await mailbox.headlines([REF])).values()

    assert found.subject == one
    assert headline.subject == one


async def test_a_name_and_a_file_name_are_one_line(
    fake_service: FakeService, mailbox: Mailbox
) -> None:
    found = await _read(
        fake_service, mailbox, sender_name="Ann\nSubject: x", filename="a\r\nb.pdf"
    )

    assert found.sender is not None
    assert found.sender.name == "Ann Subject: x"
    assert found.attachments[0].filename == "a b.pdf"
    # The text of a mail has its lines.
    assert found.text == "Hello.\n\nBye."


@pytest.mark.parametrize("render", RENDERS, ids=lambda r: r.__module__.split(".")[-2])
async def test_no_break_of_the_sender_makes_a_line_of_a_prompt(
    fake_service: FakeService, mailbox: Mailbox, render: Callable[[MailMessage], str]
) -> None:
    plain = render(await _read(fake_service, mailbox))
    broken = await _read(
        fake_service,
        mailbox,
        subject="Re\n\nNew",
        sender_name="Ann\nExample",
        filename="a\nb.pdf",
    )

    assert render(broken) == plain
