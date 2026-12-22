"""A long HTML mail is read beside the event loop, so one mail holds up
nobody else."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox, service
from benethos_mailbox_common.mail import beside

from ..agents_fake import ACCOUNT, FakeService, wire_message

REF = MessageRef(account_id=ACCOUNT, message_id="m1")


async def test_a_long_html_mail_is_read_beside_the_loop(
    fake_service: FakeService, mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    where: list[int] = []
    whole = service.as_message

    def read(*args: Any) -> Any:
        where.append(threading.get_ident())
        return whole(*args)

    monkeypatch.setattr(service, "as_message", read)
    for size in (1, beside.LONG):
        html = "<p>" + "x" * size + "</p>"
        fake_service.add(wire_message("m1", text=None, html=html))
        assert (await mailbox.message(REF)).text == "x" * size
    here = threading.get_ident()
    assert [thread == here for thread in where] == [True, False]
