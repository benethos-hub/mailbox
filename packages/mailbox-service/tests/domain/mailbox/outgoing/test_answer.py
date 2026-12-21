"""What a reply or a forward takes from its original where the caller
names nothing, as the form of the UI shows it before anything is sent."""

from __future__ import annotations

from benethos_mailbox_service.data.models import Address, Message, Recipient
from benethos_mailbox_service.domain.mailbox import answer_of

OWN = "me@example.org"


def _original(**more: object) -> Message:
    return Message.model_validate(
        {
            "id": "m1",
            "subject": "Plans",
            "from": {"name": "Ann", "email": "ann@example.org"},
            "to": [{"email": OWN}, {"email": "bo@example.org"}],
            "cc": [{"email": "cy@example.org"}],
            **more,
        }
    )


def _emails(found: list[Recipient]) -> list[str]:
    return [one.email for one in found]


def test_a_reply_goes_to_the_sender_and_a_reply_to_all_to_the_others() -> None:
    reply = answer_of(_original(), "reply", OWN)
    assert _emails(reply.to) == ["ann@example.org"] and reply.cc == []
    assert reply.subject == "Re: Plans"
    everyone = answer_of(_original(), "reply_all", OWN)
    assert _emails(everyone.cc) == ["bo@example.org", "cy@example.org"]


def test_a_reply_to_wins_and_a_forward_names_nobody() -> None:
    answered = _original(reply_to=[Address(email="desk@example.org")])
    assert _emails(answer_of(answered, "reply", OWN).to) == ["desk@example.org"]
    forward = answer_of(_original(), "forward", OWN)
    assert forward.to == [] and forward.subject == "Fwd: Plans"


def test_an_original_without_anybody_leaves_the_fields_empty() -> None:
    alone = Message.model_validate({"id": "m2", "subject": "Re: Plans"})
    answer = answer_of(alone, "reply", OWN)
    assert answer.to == [] and answer.cc == [] and answer.subject == "Re: Plans"
