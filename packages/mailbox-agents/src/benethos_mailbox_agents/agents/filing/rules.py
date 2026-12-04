"""The list of ``filing``: which keywords put mail into which folder.

A rule names the keywords a message carries, all of them, and one of two
targets: ``move``, a folder from the top, or ``below``, a folder below
the one the message goes to or lies in. The target of a message is the
``move`` of the first rule with a move that fits, with the ``below`` of
the first rule with a below that fits under it. A message in a folder of
the owner, one without a role, goes only below that folder. The list
waits for the keywords ``on`` names, or without ``on`` for every keyword
of its rules.

A message of a refused list names the place of a rule, never a keyword
or a folder: both are the owner's own text. See
docs/mailbox-agents/concept/agent-filing.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field, field_validator, model_validator

from ...contract import ListRule, RuleList, folder_path, from_top

__all__ = ["Rule", "Rules", "Target"]


class Rule(ListRule):
    """The keywords a message carries, all of them, and where it goes:
    ``move``, a folder from the top, or ``below``, a folder below."""

    move: str | None = Field(default=None, min_length=1, max_length=200)
    below: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("move", "below")
    @classmethod
    def _folder(cls, value: str | None) -> str | None:
        return None if value is None else folder_path(value)

    @model_validator(mode="after")
    def _one_target(self) -> Rule:
        if (self.move is None) == (self.below is None):
            raise ValueError("a rule names move or below, one of them")
        return self


@dataclass(frozen=True, slots=True)
class Target:
    """Where a message goes, and the places of the rules, from 1, that
    gave its move and its below."""

    path: str
    move: int | None = None
    below: int | None = None

    @property
    def place(self) -> int:
        """The place of the rule that leads: the move's, else the below's."""
        found = self.move if self.move is not None else self.below
        return found or 0


def _under(folder: str, below: str) -> str:
    """``below`` under ``folder``, unless ``folder`` is it already."""
    if folder == below or folder.endswith(f"/{below}"):
        return folder
    return f"{folder}/{below}"


class Rules(RuleList[Rule]):
    """The whole list: what it waits for, and its rules in order."""

    rules: tuple[Rule, ...] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _spelt_alike(self) -> Rules:
        """Refuse two folders that differ in case only: the executor
        refuses a folder whose name exists in another case, so the second
        would never be made. The message names the places of the rules."""
        spelt: dict[str, tuple[str, int]] = {}
        for place, rule in enumerate(self.rules, 1):
            for path in self._paths_of(rule):
                first = spelt.setdefault(path.casefold(), (path, place))
                if first[0] != path:
                    raise ValueError(
                        f"rule {place}: a folder differs from one of rule "
                        f"{first[1]} in case only"
                    )
        return self

    def _paths_of(self, rule: Rule) -> list[str]:
        paths = list(from_top(rule.move)) if rule.move else []
        if rule.below:
            paths += from_top(rule.below)
            paths += [_under(m.move, rule.below) for m in self.rules if m.move]
        return paths

    def target(
        self, keywords: tuple[str, ...], *, in_inbox: bool, own_folder: str | None
    ) -> Target | None:
        """Where a message with ``keywords`` goes. From the inbox to the
        ``move`` of the first rule with a move that fits, with the
        ``below`` of the first rule with a below that fits under it. From a
        folder of the owner, ``own_folder``, only below it, unless it is
        that target already: a move that went through while its keyword
        did not, which is then set. Else nowhere."""
        carried = frozenset(keyword.casefold() for keyword in keywords)
        fitting = [(n, r) for n, r in enumerate(self.rules, 1) if r.fits(carried)]
        moved = next(((n, r.move) for n, r in fitting if r.move), None)
        under = next(((n, r.below) for n, r in fitting if r.below), None)
        if moved is not None:
            whole = (
                Target(moved[1], move=moved[0])
                if under is None
                else Target(_under(moved[1], under[1]), move=moved[0], below=under[0])
            )
            if in_inbox or own_folder == whole.path:
                return whole
        if not in_inbox and own_folder is not None and under is not None:
            return Target(_under(own_folder, under[1]), below=under[0])
        return None

    def folders(self) -> frozenset[str]:
        """Every folder a move of the list names, every folder above it,
        and every move with a below under it: the folders the agent may
        make from the top."""
        found: set[str] = set()
        moves = [rule.move for rule in self.rules if rule.move]
        belows = [rule.below for rule in self.rules if rule.below]
        for move in moves:
            found.update(from_top(move))
            for below in belows:
                found.update(from_top(_under(move, below)))
        return frozenset(found)

    def belows(self) -> frozenset[str]:
        """Every folder a below names, with those above it, relative to
        the folder it is made in."""
        found: set[str] = set()
        for rule in self.rules:
            if rule.below:
                found.update(from_top(rule.below))
        return frozenset(found)
