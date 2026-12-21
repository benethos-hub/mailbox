"""A refusal on a page is a sentence in the page's words (UI 4.7)."""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, ValidationError

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.web.pages.forms import first_problem
from benethos_mailbox_service.web.pages.refusals import in_page_words, sentence

from ...ui_helpers import csrf_of, post

pytestmark = pytest.mark.usefixtures("master_key")


def _refusal(page: str) -> str:
    """The text of the page's one refusal."""
    [said] = re.findall(r'class="notice err"[^>]*>(.*?)</div>', page, re.S)
    return html.unescape(said).strip()


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("a user needs a name", "A user needs a name."),
        ("tick at least one user.", "Tick at least one user."),
        ("Grant 1: valid until is past", "Grant 1: valid until is past."),
        # What was typed keeps its own case.
        ("abc is no number", "abc is no number."),
        ("imap.example.org did not answer", "imap.example.org did not answer."),
        ("", ""),
    ],
)
def test_a_refusal_becomes_a_sentence(given: str, said: str) -> None:
    assert sentence(given) == said


def test_the_refusals_met_most_are_said_in_the_page_words() -> None:
    assert in_page_words("the current password is not right") == (
        "Your password is not right."
    )
    assert in_page_words("cannot grant or manage rights the caller lacks") == (
        "You can hand out only rights you hold yourself."
    )
    # Any other text of the domain only becomes a sentence.
    assert in_page_words("a user named anna exists") == "A user named anna exists."


class _Form(BaseModel):
    ids: list[str] = Field(max_length=2)
    events: list[str] = Field(min_length=1)
    days: int = 1


@pytest.mark.parametrize(
    ("fields", "labels", "said"),
    [
        (
            {"ids": ["a", "b", "c"], "events": ["x"]},
            {"ids": "Ticked"},
            "Ticked: choose at most 2",
        ),
        ({"ids": [], "events": []}, None, "Events: choose at least one"),
        ({"ids": [], "events": ["x"], "days": "x"}, None, "Days: write a whole number"),
    ],
)
def test_a_model_refusal_has_no_validator_sentence(
    fields: dict[str, object], labels: dict[str, str] | None, said: str
) -> None:
    with pytest.raises(ValidationError) as refused:
        _Form.model_validate(fields)
    assert first_problem(refused.value, labels) == said


def test_a_webhook_without_an_event_says_so(ui: TestClient, services: Services) -> None:
    services.vault.initialize()
    page = post(
        ui, "/ui/webhooks", {"url": "https://hooks.example.com/x", "every": "1"}
    )
    assert page.status_code == 400
    assert _refusal(page.text) == "Choose at least one event."


def test_a_mail_without_a_recipient_says_where_to_name_one(
    ui: TestClient, account_id: str
) -> None:
    form = ui.get(f"/ui/accounts/{account_id}/compose").text
    key = re.search(r'name="idempotency_key" value="([^"]+)"', form)
    assert key is not None
    fields = {
        "csrf_token": csrf_of(form),
        "idempotency_key": key.group(1),
        "subject": "Hello",
        "text": "Hi",
        "do": "send",
    }
    page = ui.post(f"/ui/accounts/{account_id}/compose", data=fields)
    assert page.status_code == 400
    assert _refusal(page.text) == "Name at least one recipient in To, Cc or Bcc."


def test_a_user_that_exists_is_a_sentence(ui: TestClient) -> None:
    page = post(ui, "/ui/users", {"name": "admin"})
    assert _refusal(page.text) == "A user named admin exists."


def test_a_grant_without_its_accounts_says_what_to_choose(ui: TestClient) -> None:
    page = post(
        ui, "/ui/users", {"name": "anna", "grants": "1", "g0_allow": "mail.read"}
    )
    assert _refusal(page.text) == (
        "Each grant needs its accounts: choose at least one, or every account."
    )


def test_a_loaded_grant_that_sends_names_the_field_of_its_addresses(
    ui: TestClient,
) -> None:
    fields = {
        "name": "anna",
        "grants": "1",
        "g0_accounts": "*",
        "g0_allow": "send",
        "g0_loaded": "sender",
    }
    page = post(ui, "/ui/users", fields)
    assert (
        _refusal(page.text) == "Grant 1 may send: name the addresses in Send only to."
        " The field is marked below."
    )


def test_a_wrong_password_says_whose(ui: TestClient) -> None:
    fields = {
        "current_password": "not the one",
        "new_password": "a long new passphrase",
        "repeat_password": "a long new passphrase",
    }
    page = post(ui, "/ui/password", fields)
    assert _refusal(page.text) == (
        "Your password is not right. The field is marked below."
    )


def test_a_batch_without_ticks_is_a_sentence(ui: TestClient) -> None:
    page = post(ui, "/ui/users/batch", {"action": "disable"})
    assert _refusal(page.text) == "Tick at least one user."
