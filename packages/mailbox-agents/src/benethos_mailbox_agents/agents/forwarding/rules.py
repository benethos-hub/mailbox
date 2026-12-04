"""The list of ``forwarding``: which keywords send a forward of a message,
as a draft and, where a rule asks for it, sent, to which addresses.

A rule names the keywords a message carries, all of them, the addresses
the forward goes to, its form, ``inline`` or as an ``attachment``,
whether the sender check of the message must pass before a draft is made,
and whether the draft is then sent (``send``, false when left out).
The first rule that fits holds. The list waits for the keywords ``on``
names, or without ``on`` for every keyword of its rules.

A message of a refused list names the place of a rule, never an address
or a keyword: both are the owner's own text. See
docs/mailbox-agents/concept/agent-forwarding.md.
"""

from __future__ import annotations

from pydantic import Field, StrictBool, field_validator

from ...contract import CheckedRule, ForwardForm, RuleList

__all__ = ["Rule", "Rules"]

# The longest address, as SMTP allows a path.
_LONGEST = 254


class Rule(CheckedRule):
    """The keywords a message carries, all of them, and the forward it
    gets: to whom, in which form, whether its sender check must pass, and
    whether it is sent."""

    to: tuple[str, ...] = Field(min_length=1, max_length=5)
    forward_as: ForwardForm = "inline"
    send: StrictBool = False

    @field_validator("to")
    @classmethod
    def _addresses(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """Each address with one @ and no white space, kept in lower case
        and once, in the order of the list."""
        for address in value:
            local, at, domain = address.partition("@")
            if (
                not (local and at and domain)
                or "@" in domain
                or any(c.isspace() for c in address)
                or len(address) > _LONGEST
            ):
                raise ValueError(
                    "an address of to is one @ between two parts, no white "
                    f"space, at most {_LONGEST} characters"
                )
        return tuple(dict.fromkeys(address.casefold() for address in value))


class Rules(RuleList[Rule]):
    """The whole list: what it waits for, and its rules in order."""

    rules: tuple[Rule, ...] = Field(min_length=1, max_length=50)

    def recipients(self) -> frozenset[str]:
        """Every address of the list, in lower case."""
        return frozenset(address for rule in self.rules for address in rule.to)

    def sends_to(self) -> frozenset[str]:
        """The addresses of the rules that send, in lower case."""
        return frozenset(
            address for rule in self.rules if rule.send for address in rule.to
        )
