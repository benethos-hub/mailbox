"""The recognizer ``alike``: the category earlier decisions of the model
gave to mails alike this one.

A dimension that names ``alike`` compares a new mail with the mails of
that dimension the model decided before and the check kept. When at
least ``ALIKE_NEIGHBOURS`` of them are at least ``ALIKE_THRESHOLD`` alike
and all agree, the mail takes their category, ``none`` among them, and
the model is not asked. Their category must be one the model could have
chosen for this mail. Else, and for the share of mails
``ALIKE_CHECK_PERCENT`` sends to the model all the same, the model
decides, and its checked answer becomes an example for later mail. The
space of a dimension is its name and a digest of its categories with a
topic, so a change of the topics starts with none and a change
elsewhere keeps them. See
docs/mailbox-agents/concept/categorization-chain.md.
"""

from __future__ import annotations

import json

from benethos_mailbox_common.values import secret

from ...contract import Context, Exemplar, Exemplars, Neighbour
from ...records import Decision, MailMessage
from .choice import Choice, Recognizer
from .dimensions import Chain, Dimension
from .groups import NONE
from .schema import render

__all__ = ["ALIKE", "Alike", "ChainExemplars", "checked", "space_of"]

# The match of a category earlier decisions found.
ALIKE = "alike"


def space_of(dimension: Dimension) -> str:
    """The space of ``dimension``: its name and twelve characters of a
    digest of its categories with a topic, their names and topics."""
    topics = sorted((c.name, c.topic or "") for c in dimension.topical)
    return f"{dimension.name}-{secret.digest(json.dumps(topics))[:12]}"


def checked(message_id: str, percent: int) -> bool:
    """Whether the mail is one of the share the model decides all the
    same: by a digest of its id, so a run repeats."""
    return int(secret.digest(message_id)[:8], 16) % 100 < percent


def _agreed(near: list[Neighbour]) -> str | None:
    """The category the neighbours share, None when they differ."""
    values = {n.value for n in near}
    return values.pop() if len(values) == 1 else None


class Alike(Recognizer):
    """The category of earlier decisions of the model alike the mail. It
    asks no chat model, so a list counts no call for it, and decides in
    ``decide`` alone, before ``topic``, whose answer it stands for."""

    name = ALIKE
    version = "1"
    stands_for = "topic"

    def asks_model(self, dimension: Dimension) -> bool:
        return False

    def decides(self, dimension: Dimension) -> bool:
        return self.applies(dimension)

    def applies(self, dimension: Dimension) -> bool:
        return bool(dimension.alike) and bool(dimension.topical)

    async def decide(
        self, dimension: Dimension, message: MailMessage, context: Context
    ) -> Choice | None:
        address = message.sender.email if message.sender else None
        candidates = {c.name for c in dimension.candidates(address)}
        if not candidates:
            # topic would not ask the model: nothing alike stands for it,
            # and no text is embedded.
            return None
        terms = context.alike.terms
        near = await context.alike.neighbours(
            space_of(dimension),
            render(message),
            least=terms.threshold,
            thread_id=message.thread_id,
        )
        if len(near) < terms.neighbours:
            return None
        near = near[: terms.neighbours]
        category = _agreed(near)
        if category is None:
            return None
        if category != NONE and category not in candidates:
            return None
        if checked(message.ref.message_id, terms.check_percent):
            # The model decides, and its answer records what they said.
            return Choice(NONE, {ALIKE: category}, settled=False)
        details = {
            "match": ALIKE,
            "neighbours": str(len(near)),
            "similarity": f"{min(n.similarity for n in near):.3f}",
            "nearest": near[0].message_id,
        }
        if dimension.match(address) is not None:
            # A rule names the sender: no candidate for the list.
            details["named"] = "yes"
        named = dimension.named(category)
        if named is not None and named.hold:
            details["hold"] = "yes"
        return Choice(category, details)


class ChainExemplars(Exemplars):
    """The examples of a decision of ``categorization``: for each dimension
    with ``alike``, the category the model chose and the check kept,
    ``none`` included, in the space of the dimension."""

    def __init__(self, chain: Chain) -> None:
        self._chain = chain

    def spaces(self) -> frozenset[str]:
        return frozenset(
            space_of(d) for d in self._chain.dimensions if Alike().applies(d)
        )

    def text(self, message: MailMessage, space: str) -> str | None:
        """What the model reads, the same for every space."""
        return render(message) if space in self.spaces() else None

    def of(self, decision: Decision) -> list[Exemplar]:
        found: list[Exemplar] = []
        for index, dimension in enumerate(self._chain.dimensions):
            if not Alike().applies(dimension):
                continue
            prefix = "" if index == 0 else f"{dimension.name}."
            match = decision.details.get(f"{prefix}match")
            # The answer of topic, a category or none, made among all its
            # categories: one made among a sender's alone would settle a
            # mail of another sender among choices the model never had. A
            # field the check dropped is gone from the decision.
            among = decision.details.get(f"{prefix}among")
            by_topic = match in ("topic", NONE) and among == "all"
            value = (
                decision.label if index == 0 else decision.fields.get(dimension.name)
            )
            if by_topic and value is not None:
                found.append(Exemplar(space_of(dimension), value))
        return found
