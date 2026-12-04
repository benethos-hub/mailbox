"""What is told of the decision of an agent on one message, to a peer
that asked over A2A and to an agent a message is handed to: the label,
the fields where they go along, and whether each was backed by a quote,
never the quote or anything else of the mail. See
docs/mailbox-agents/concept/a2a.md."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .decisions import LABEL, Decision

__all__ = ["Classified", "NotClassified", "NotClassifiedReason"]

# Why a message was not classified, as a peer is told.
NotClassifiedReason = Literal[
    "message_gone",
    "message_refused",
    "limit_reached",
    "answer_refused",
    "unavailable",
]


class Classified(BaseModel):
    """The decision of an agent on one message, for a peer.

    ``label`` and ``fields`` are the decision's own. ``found`` says per
    field, the label under ``label``, whether its quote was found in the
    mail or code chose it. ``version`` is the agent's prompt version.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent: str
    version: str
    label: str
    source: Literal["baseline", "model"]
    fields: dict[str, str] = Field(default_factory=dict)
    found: dict[str, bool] = Field(default_factory=dict)
    refused: str | None = None

    @classmethod
    def of(
        cls, agent: str, version: str, decision: Decision, *, fields: bool
    ) -> Classified:
        """What is told of ``decision`` of the agent ``agent`` under
        ``version``: never a quote and never a detail, its fields with
        whether each quote was found only with ``fields``."""
        found = {item.field: item.found is True for item in decision.evidence}
        told = dict(decision.fields) if fields else {}
        return cls(
            agent=agent,
            version=version,
            label=decision.label,
            source=decision.source,
            fields=told,
            found={LABEL: found.get(LABEL, True)}
            | {name: found.get(name, True) for name in told},
            refused=decision.refused,
        )


class NotClassified(BaseModel):
    """A message the agent could not classify, and why."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent: str
    reason: NotClassifiedReason
