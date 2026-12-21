"""A reply or a forward shows who gets it and what it answers: the
fields filled as the service would fill them, the account it goes out
from, the original's text in a fold, and the question of Send naming
the recipients."""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Address

from ...conftest import memory_of


def _field(page: str, name: str) -> str:
    found = re.search(rf'<input id="f-{name}" name="{name}" value="([^"]*)"', page)
    assert found, name
    return html.unescape(found[1])


@pytest.fixture
def original(services: Services, account_id: str) -> str:
    """m1 from Alice to this account, Bob and Cy in Cc."""
    message = memory_of(services, account_id).messages[1]
    message.to = [
        Address(email="me@example.com"),
        Address(name="Bob", email="bob@example.org"),
    ]
    message.cc = [Address(email="cy@example.org")]
    return message.id


@pytest.mark.parametrize(
    ("action", "to", "cc", "subject"),
    [
        ("reply", '"Alice" <alice@example.com>', "", "Re: Invoice 1"),
        (
            "reply_all",
            '"Alice" <alice@example.com>',
            '"Bob" <bob@example.org>, cy@example.org',
            "Re: Invoice 1",
        ),
        ("forward", "", "", "Fwd: Invoice 1"),
    ],
)
def test_the_form_shows_what_the_answer_takes(
    ui: TestClient,
    account_id: str,
    original: str,
    action: str,
    to: str,
    cc: str,
    subject: str,
) -> None:
    page = ui.get(
        f"/ui/accounts/{account_id}/compose",
        params={"original": original, "action": action},
    ).text
    assert _field(page, "to") == to
    assert _field(page, "cc") == cc
    assert _field(page, "subject") == subject
    # The account it goes out from, read only.
    assert '<span class="mono" id="f-from">me@example.com</span>' in page
    # The original's text in a fold.
    assert "<summary>The original</summary>" in page
    assert '<pre class="mail-body">' in page
    # Send and Put in outbox name the recipients in their question.
    assert page.count('data-confirm-names="f-to f-cc f-bcc"') >= 1
