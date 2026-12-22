"""What confirms a step that changes much: the password once more, and a
code or a passkey where the user has a second factor. Values only,
``AuthService.reconfirm`` checks them."""

from __future__ import annotations

from dataclasses import dataclass

from ...data.secrets import Party


@dataclass(frozen=True, slots=True)
class Answer:
    """What the browser answered to a challenge the server kept: the party
    it answered, the challenge and the answer as JSON."""

    party: Party
    challenge: str
    answer: str


@dataclass(frozen=True, slots=True)
class Proof:
    """The password once more, and a code or the browser's answer to a
    passkey challenge where the user has a second factor: what confirms a
    step that changes much (``AuthService.reconfirm``)."""

    password: str = ""
    code: str = ""
    answer: Answer | None = None
