"""The list an actor reads: the keywords it waits for (``On``), a rule
that names the keywords a message carries (``ListRule``, with
``CheckedRule`` for one that says whether the sender check must pass
first), the methods of the whole list over its rules (``RuleList``),
and one loader. Each actor keeps its own rules, with their own fields
and bounds.

A message of a refused list names the place of a rule, never its text:
a keyword, a folder, an address or an id is the owner's own. See
docs/mailbox-agents/concept/agent-contract.md.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..errors import ConfigError, describe_invalid
from ..settings import KEYWORD_FORM
from .waiting import is_pattern, waits_for

__all__ = ["CheckedRule", "ListRule", "On", "RuleList", "load_list"]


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


class ListRule(BaseModel):
    """The keywords a message carries, all of them, for the rule to fit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    keywords: tuple[str, ...] = Field(min_length=1, max_length=10)

    @field_validator("keywords")
    @classmethod
    def _keywords(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not all(KEYWORD_FORM.fullmatch(keyword) for keyword in value):
            raise ValueError("a keyword is lower case letters, digits and dashes")
        return value

    def fits(self, carried: frozenset[str]) -> bool:
        """Whether a message that carries ``carried``, in lower case,
        carries every keyword of the rule."""
        return all(keyword in carried for keyword in self.keywords)


class CheckedRule(ListRule):
    """A rule that says whether the sender check of a message must pass
    before it acts, ``required`` when left out."""

    sender_check: Literal["required", "off"] = "required"


R = TypeVar("R", bound=ListRule)
L = TypeVar("L", bound=BaseModel)


class RuleList(BaseModel, Generic[R]):
    """The whole list: what it waits for, and its rules in order. A list
    names its field ``rules`` anew with its own bounds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    on: On | None = None
    rules: tuple[R, ...]

    def waiting(self) -> tuple[str, ...]:
        """The keywords the list waits for, as patterns: those ``on``
        names, or without ``on`` those of its rules."""
        if self.on is not None:
            return tuple(self.on.keywords)
        return tuple(dict.fromkeys(k for rule in self.rules for k in rule.keywords))

    def waits_for(self, keyword: str) -> bool:
        """Whether the list waits for ``keyword``, case aside."""
        return waits_for(self.waiting(), keyword)

    def first(self, keywords: tuple[str, ...]) -> tuple[int, R] | None:
        """The first rule that fits a message with ``keywords``, with its
        place from 1, or None."""
        carried = frozenset(keyword.casefold() for keyword in keywords)
        return next(
            ((n, rule) for n, rule in enumerate(self.rules, 1) if rule.fits(carried)),
            None,
        )

    def checks_senders(self) -> bool:
        """Whether a rule waits for a passed sender check."""
        return any(
            isinstance(rule, CheckedRule) and rule.sender_check == "required"
            for rule in self.rules
        )


def load_list(path: Path, model: type[L], name: str) -> L:
    """The list of the agent ``name`` at ``path``, a JSON file, as
    ``model``, or a :class:`ConfigError` that says what is wrong with it:
    the place of a rule, never its text."""
    try:
        # utf-8-sig: an editor may start the file with the mark of UTF-8.
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError) as exc:
        # A ValueError: a file in another encoding than UTF-8.
        raise ConfigError(
            f"the {name} list {path.name} cannot be read ({type(exc).__name__})"
        ) from None
    try:
        data = json.loads(text)
    except ValueError:
        raise ConfigError(f"the {name} list {path.name} is no JSON") from None
    try:
        return model.model_validate(data)
    except ValueError as exc:
        raise ConfigError(
            f"the {name} list {path.name}: {describe_invalid(exc)}"
        ) from None
