"""A mail whose HTML no text can be made of: its page and the reply to it
are there all the same, with a line in place of its body."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_common.mail import plaintext
from benethos_mailbox_service.assembly import Services

from ...conftest import memory_of

LINE = "Left out, no text can be made of its HTML."
WORDS = "a word of the mail"


@pytest.fixture
def unreadable(
    services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    message = memory_of(services, account_id).messages[2]
    message.text_body, message.html_body = None, f"<p>{WORDS}</p>"

    def raises(text: str | None, html: str | None) -> str:
        raise plaintext.UnreadableError("no text can be made of the HTML (IndexError)")

    monkeypatch.setattr(plaintext, "mail_text", raises)


@pytest.mark.usefixtures("unreadable")
def test_the_page_of_the_mail_shows_the_rest(
    ui: TestClient, account_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        answer = ui.get(f"/ui/accounts/{account_id}/mail/m2")
    assert answer.status_code == 200
    assert "Hello 2" in answer.text and "alice@example.com" in answer.text
    assert f'<div class="empty">{LINE}</div>' in answer.text
    assert "shown here as text" not in answer.text and "No text." not in answer.text
    [line] = [r for r in caplog.records if r.name.endswith("mailbox.body_left_out")]
    said = line.getMessage()
    assert f"opened message m2 of {account_id} without its body" in said
    assert "IndexError" in said and WORDS not in said and "Hello" not in said


@pytest.mark.usefixtures("unreadable")
@pytest.mark.parametrize("action", ["reply", "forward"])
def test_the_form_that_answers_it_opens(
    ui: TestClient, account_id: str, action: str
) -> None:
    answer = ui.get(
        f"/ui/accounts/{account_id}/compose",
        params={"action": action, "original": "m2"},
    )
    assert answer.status_code == 200
    fold = answer.text.split("<summary>The original</summary>", 1)[1]
    assert LINE in fold.split("</details>", 1)[0]
