"""The list of ``handover``: which keywords hand a message to another
agent, to which one, and the results of which agents go along.

A rule names the keywords a message carries, all of them, the id of the
other agent at the gateway (``to``), the labels of the agents whose
results go along (``results``, none when left out), such as
``summarizing`` or ``categorization/bookkeeping``, what of the mail goes
along beyond them (``include``: ``text`` for its sender, subject and
text, ``attachments`` for a one-time link to each of its attachments,
nothing when left out), and whether the sender check of the message must
pass first (``sender_check``, ``required`` when left out). The first rule
that fits holds. The list waits for the keywords ``on`` names, or without
``on`` for every keyword of its rules.

A message of a refused list names the place of a rule, never an id, a
label or a keyword: all are the owner's own text. See
docs/mailbox-agents/concept/agent-handover.md.
"""

from __future__ import annotations

import re

from pydantic import Field, field_validator

from ...contract import CheckedRule, Included, RuleList

__all__ = ["Rule", "Rules"]

# The id of an agent at the gateway: one part of a path.
TARGET_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
# The label of an agent, with its instance after a slash when it has one.
LABEL_FORM = re.compile(r"[a-z][a-z0-9_]*(/[a-z][a-z0-9-]{0,39})?")


class Rule(CheckedRule):
    """The keywords a message carries, all of them, the agent it is handed
    to, the results and what of the mail go along, and whether its sender
    check must pass."""

    to: str
    results: tuple[str, ...] = Field(default=(), max_length=10)
    include: tuple[Included, ...] = ()

    @field_validator("to")
    @classmethod
    def _target(cls, value: str) -> str:
        if not TARGET_FORM.fullmatch(value):
            raise ValueError(
                "to is the id of an agent at the gateway: letters, digits, "
                "dots, colons, dashes and underscores, at most 128"
            )
        return value

    @field_validator("results")
    @classmethod
    def _labels(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """Each label an agent's name, with an instance after a slash,
        kept once in the order of the list."""
        if not all(LABEL_FORM.fullmatch(label) for label in value):
            raise ValueError(
                "a result is the name of an agent, with its instance after a "
                "slash, such as categorization/bookkeeping"
            )
        return tuple(dict.fromkeys(value))

    @field_validator("include")
    @classmethod
    def _once(cls, value: tuple[Included, ...]) -> tuple[Included, ...]:
        """Each kind once, in the order of the list."""
        return tuple(dict.fromkeys(value))


class Rules(RuleList[Rule]):
    """The whole list: what it waits for, and its rules in order."""

    rules: tuple[Rule, ...] = Field(min_length=1, max_length=50)
