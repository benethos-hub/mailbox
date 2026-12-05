"""The models of callers: the recipients of a grant are what a send may
address, so they hold nothing a recipient of a send cannot hold."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from benethos_mailbox_service.data.models import Grant


@pytest.mark.parametrize(
    "recipient",
    ["a\x00b@example.org", "a\x1cb@example.org", "*@exa\x94mple.org", "me@\x9b.org"],
)
def test_a_recipient_of_a_grant_holds_no_control_character(recipient: str) -> None:
    with pytest.raises(ValidationError):
        Grant(accounts=["*"], allow=["send"], recipients=[recipient])


@pytest.mark.parametrize(
    "recipient", ["*", "*@example.org", "me@example.org", "jö@exämple.org"]
)
def test_the_forms_of_a_recipient_stay(recipient: str) -> None:
    grant = Grant(accounts=["*"], allow=["send"], recipients=[recipient])
    assert grant.recipients == [recipient]
