"""``Classifier``: an agent that reads a message and answers a question
about it, by rules or with the model. Every agent that reads the text of
a mail is one. Its counterpart is the :class:`~.actor.Actor`, which sees
where a message lies and never asks a model. See
docs/mailbox-agents/concept/agent-contract.md."""

from __future__ import annotations

from ..errors import ContractError
from .agent import Action, Agent

__all__ = ["Classifier"]


class Classifier(Agent):
    """An agent that reads a message and answers a question about it, with
    rules or with the model. A classifier drafts and sends no forward and
    hands no message to another agent: what it reads may hold what a
    forward or a hand-over would carry away."""

    @classmethod
    def validate_definition(cls) -> None:
        super().validate_definition()
        if cls.actions & {Action.DRAFT_FORWARD, Action.SEND_FORWARD, Action.HAND_OVER}:
            raise ContractError(
                f"{cls.name}: a classifier drafts and sends no forward"
                " and hands no message over"
            )
