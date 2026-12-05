"""What an agent keeps for later mail to be compared with: the values of
its decisions the model chose, each in a space of its own, such as a
dimension of a list. The runtime keeps each with the vector of the text
it embedded for that space. Its spaces and the text it embeds for a
message let the examples be embedded anew under another embedding
model. See docs/mailbox-agents/concept/agent-contract.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..records import Decision, MailMessage

__all__ = ["NO_EXEMPLARS", "Exemplar", "Exemplars"]


@dataclass(frozen=True, slots=True)
class Exemplar:
    """A value of a decision of the model a later mail may be compared
    with: its space and the value."""

    space: str
    value: str


class Exemplars:
    """The exemplars of an agent's decisions. None by default: an agent
    that compares no mail with earlier ones keeps nothing."""

    def of(self, decision: Decision) -> list[Exemplar]:
        """The values of ``decision`` the model chose and the check kept,
        each in the space it was asked ``neighbours`` for."""
        return []

    def spaces(self) -> frozenset[str]:
        """The spaces it has now: the examples of another space are no
        longer searched, and not embedded anew."""
        return frozenset()

    def text(self, message: MailMessage, space: str) -> str | None:
        """The text of ``message`` it embeds for ``space``, None for a
        space it does not have."""
        return None


NO_EXEMPLARS = Exemplars()
