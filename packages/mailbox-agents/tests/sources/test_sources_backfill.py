"""The messages of a backfill across accounts: an account that did not
answer ends it, so its messages are not left out without a word. One
that cannot list the folder asked has none to give."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox

from ..agents_fake import ACCOUNT, FakeService, wire_message


def _incomplete(
    fake_service: FakeService, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """The list across accounts, with one account that did not answer."""
    real = fake_service._list

    def listed(request: httpx.Request, parts: list[str]) -> httpx.Response:
        page = json.loads(real(request, parts).content)
        page["incomplete"] = [
            {"account_id": "acc_away", "code": code, "message": "no answer"}
        ]
        page["not_answering"] = ["acc_away: no answer"]
        return httpx.Response(200, json=page)

    monkeypatch.setattr(fake_service, "_list", listed)


async def test_an_account_that_did_not_answer_ends_the_backfill(
    fake_service: FakeService, mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_service.add(wire_message("m1"), change=None)
    _incomplete(fake_service, monkeypatch, "provider_unavailable")

    with pytest.raises(MailboxUnavailableError) as raised:
        await mailbox.recent(date(2026, 11, 10), roles=("inbox",))

    assert "acc_away (provider_unavailable)" in str(raised.value)
    assert "no answer" not in str(raised.value)


async def test_an_account_that_cannot_list_the_folder_is_left_out(
    fake_service: FakeService, mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_service.add(wire_message("m1"), change=None)
    _incomplete(fake_service, monkeypatch, "not_supported")

    found = await mailbox.recent(date(2026, 11, 10), roles=("inbox",))

    assert found == [MessageRef(account_id=ACCOUNT, message_id="m1")]
