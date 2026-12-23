"""Send with a time typed in Send at: the time is for Put in outbox, so
the form comes back saying so, with what was typed, and nothing goes
out. Both forms, a new message and a stored draft."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import memory_of
from ...ui_helpers import post

LATER = "2030-01-02T09:30"
TYPED = {"to": "bob@example.org", "subject": "Plan", "text": "first"}
SAID = "Choose Put in outbox, or empty Send at to send now."


def test_send_with_a_time_comes_back_naming_put_in_outbox(
    ui: TestClient, services: Services, account_id: str
) -> None:
    url = f"/ui/accounts/{account_id}/compose"
    refused = post(ui, url, {**TYPED, "send_at": LATER, "do": "send"})
    assert refused.status_code == 400
    assert SAID in refused.text
    assert f'value="{LATER}"' in refused.text and 'value="Plan"' in refused.text
    assert memory_of(services, account_id).outbox == []
    # Empty, Send sends at once.
    sent = post(ui, url, {**TYPED, "send_at": "", "do": "send"})
    assert "Sent." in sent.text


def test_a_draft_sent_with_a_time_comes_back_as_well(
    ui: TestClient, services: Services, account_id: str
) -> None:
    saved = post(ui, f"/ui/accounts/{account_id}/compose", {**TYPED, "do": "save"})
    draft = saved.url.path
    refused = post(ui, draft, {**TYPED, "send_at": LATER, "do": "send"})
    assert refused.status_code == 400 and SAID in refused.text
    assert memory_of(services, account_id).outbox == []
    assert ui.get(draft).status_code == 200


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("2020-01-02T09:30", "The time lies in the past."),
        ("2999-01-02T09:30", "The time lies more than 30 days ahead."),
    ],
)
def test_a_time_the_outbox_refuses_is_named_as_the_form_calls_it(
    ui: TestClient, services: Services, account_id: str, typed: str, said: str
) -> None:
    url = f"/ui/accounts/{account_id}/compose"
    refused = post(ui, url, {**TYPED, "send_at": typed, "do": "queue"})
    assert refused.status_code == 400
    assert said in refused.text and "send_at lies" not in refused.text
    assert f'value="{typed}"' in refused.text
    [field] = re.findall(r'<input[^>]*id="f-send_at"[^>]*>', refused.text)
    assert "aria-invalid" in field
