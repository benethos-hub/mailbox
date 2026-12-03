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

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...contract import KEYWORD_FORM, Included, is_pattern, waits_for
from ...errors import ConfigError, describe_invalid

__all__ = ["On", "Rule", "Rules", "load_rules"]

# The id of an agent at the gateway: one part of a path.
TARGET_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
# The label of an agent, with its instance after a slash when it has one.
LABEL_FORM = re.compile(r"[a-z][a-z0-9_]*(/[a-z][a-z0-9-]{0,39})?")


class On(BaseModel):
    """The keywords the list waits for, a ``*`` at the end of one for
    every keyword it starts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    keywords: tuple[str, ...] = Field(min_length=1, max_length=50)

    @field_validator("keywords")
    @classmethod
    def _patterns(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not all(is_pattern(pattern) for pattern in value):
            raise ValueError(
                "a keyword of on is lower case letters, digits and dashes, "
                "a * at its end for every keyword it starts"
            )
        return value


class Rule(BaseModel):
    """The keywords a message carries, all of them, the agent it is handed
    to, the results and what of the mail go along, and whether its sender
    check must pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    keywords: tuple[str, ...] = Field(min_length=1, max_length=10)
    to: str
    results: tuple[str, ...] = Field(default=(), max_length=10)
    include: tuple[Included, ...] = ()
    sender_check: Literal["required", "off"] = "required"

    @field_validator("keywords")
    @classmethod
    def _keywords(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not all(KEYWORD_FORM.fullmatch(keyword) for keyword in value):
            raise ValueError("a keyword is lower case letters, digits and dashes")
        return value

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

    def fits(self, carried: frozenset[str]) -> bool:
        """Whether a message that carries ``carried``, in lower case,
        carries every keyword of the rule."""
        return all(keyword in carried for keyword in self.keywords)


class Rules(BaseModel):
    """The whole list: what it waits for, and its rules in order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    on: On | None = None
    rules: tuple[Rule, ...] = Field(min_length=1, max_length=50)

    def waiting(self) -> tuple[str, ...]:
        """The keywords the list waits for, as patterns: those ``on``
        names, or without ``on`` those of its rules."""
        if self.on is not None:
            return tuple(self.on.keywords)
        return tuple(dict.fromkeys(k for rule in self.rules for k in rule.keywords))

    def waits_for(self, keyword: str) -> bool:
        """Whether the list waits for ``keyword``, case aside."""
        return waits_for(self.waiting(), keyword)

    def first(self, keywords: tuple[str, ...]) -> tuple[int, Rule] | None:
        """The first rule that fits a message with ``keywords``, with its
        place from 1, or None."""
        carried = frozenset(keyword.casefold() for keyword in keywords)
        return next(
            ((n, rule) for n, rule in enumerate(self.rules, 1) if rule.fits(carried)),
            None,
        )


def load_rules(path: Path) -> Rules:
    """The list at ``path``, a JSON file, or a :class:`ConfigError` that
    says what is wrong with it: the place of a rule, never its text."""
    try:
        # utf-8-sig: an editor may start the file with the mark of UTF-8.
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError) as exc:
        # A ValueError: a file in another encoding than UTF-8.
        raise ConfigError(
            f"the handover list {path.name} cannot be read ({type(exc).__name__})"
        ) from None
    try:
        data = json.loads(text)
    except ValueError:
        raise ConfigError(f"the handover list {path.name} is no JSON") from None
    try:
        return Rules.model_validate(data)
    except ValueError as exc:
        raise ConfigError(
            f"the handover list {path.name}: {describe_invalid(exc)}"
        ) from None
