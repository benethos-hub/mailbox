"""The list of ``categorization``: groups of mail, each with its keyword.

An entry names a group, the keyword its mail is given, the senders that
belong to it and a topic, one line on the mail that belongs to it, which
the model is given (decided 2026-11-24). A group names senders, a topic or
both. Since 2026-12-03 a group names a keyword where it named a folder:
``categorization`` moves no mail, the actor ``filing`` files it by the
keyword. A list that still names ``folder`` or ``by_topic`` is refused
with a message that says so. The same sender rule may stand in several
groups when each of them has a topic: the model then chooses among them.
A sender is written in one of three ways:

- an address, ``service@bank-two.example``: that address alone,
- a pattern with ``*`` before the ``@``, ``*@cloudhost.example`` or
  ``mailbox*@telco.example``: every address the ``*`` fits, of that one
  domain,
- a pattern for the subdomains, ``*@*.shop.example``: every address of
  every subdomain of ``shop.example``, not of ``shop.example`` itself
  (decided 2026-11-18). The domain after ``*.`` has two names at least, so
  ``*@*.example`` is refused as too broad.

A domain alone, ``cloudhost.example``, is refused: ``categorization`` sets no
keyword a domain could mark with, and the message says what to write
instead (decided 2026-11-18). A message about a wrong rule names its group
and its place in the group's list, never the rule, which often names a
person (decided 2026-11-18). Matching ignores case. The most specific rule
wins: an address before a pattern before a pattern for the subdomains. Two
groups whose rules of the same kind both match leave the sender to no
group, so neither is guessed. See docs/mailbox-agents/concept/agent-categorization.md.

The file is JSON, read by :func:`.lists.load_chain`, which turns a list of
groups into a chain of one dimension.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Generic, Literal, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StrictBool,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from ...contract import KEYWORD_FORM

__all__ = [
    "MAX_TOPIC",
    "MAX_TOPICS",
    "GONE",
    "GONE_IN_A_CATEGORY",
    "NONE",
    "Entry",
    "Group",
    "Groups",
    "Kind",
    "Match",
    "candidates_in",
    "check_rules",
    "match_in",
    "refuse_gone",
]

# The label of a message whose sender is in no group, or in two alike. No
# group is named so, case aside, as its messages would be counted as none.
NONE = "none"

# An address longer than this matches no rule: 64 characters before the
# @, 255 after it, as much as the mail standards allow. A pattern is
# matched in time linear in the length of the address and the number of
# its *, so the limit only bounds that time.
MAX_ADDRESS = 320

# A topic is one line of at most this many characters, and at most this
# many groups have one: every topic of the groups to choose from goes into
# each call of the model.
MAX_TOPIC = 300
MAX_TOPICS = 50

_NAME = r"[^\s@*]+"
# One name of a domain, and a domain of two names at least, none empty.
_LABEL = r"[^\s@*.]+"
_DOMAIN = rf"{_LABEL}(?:\.{_LABEL})+"
_ADDRESS = re.compile(rf"^{_NAME}@{_DOMAIN}$")
_PATTERN = re.compile(rf"^[^\s@]*\*[^\s@]*@{_DOMAIN}$")
_SUBDOMAINS = re.compile(rf"^[^\s@]+@\*\.({_DOMAIN})$")
_BARE_DOMAIN = re.compile(rf"^@?{_DOMAIN}$")
_TOO_BROAD = re.compile(rf"^[^\s@]+@\*\.{_LABEL}$")


class Kind(IntEnum):
    """How specific a sender rule is, the higher the more."""

    SUBDOMAINS = 1
    PATTERN = 2
    ADDRESS = 3


def _kind(rule: str) -> Kind:
    """The kind of ``rule``, or a ValueError that says what is wrong with it
    without quoting it."""
    if _ADDRESS.match(rule):
        return Kind.ADDRESS
    if _PATTERN.match(rule):
        return Kind.PATTERN
    if _SUBDOMAINS.match(rule):
        return Kind.SUBDOMAINS
    if _BARE_DOMAIN.match(rule):
        raise ValueError(
            "is a domain: write *@ and the domain for its addresses, "
            "or *@*. and the domain for those of its subdomains"
        )
    if _TOO_BROAD.match(rule):
        raise ValueError("is too broad: the domain after *. needs two names at least")
    raise ValueError(
        "is no address and no pattern: a * stands before the @, "
        "or as *. at the start of the domain"
    )


def _place(group: object, number: int) -> str:
    """A sender rule by its group and its place in the group's list, from 1."""
    if isinstance(group, str):
        return f"group {group!r}, sender {number}"
    return f"sender {number}"


def _one_line(text: str) -> bool:
    """Whether ``text`` holds no line break and no control character: it
    stands in one line of the prompt."""
    return not any(
        unicodedata.category(character) in ("Cc", "Zl", "Zp") for character in text
    )


def _matches(rule: str, kind: Kind, address: str) -> bool:
    if kind is Kind.ADDRESS:
        return address == rule
    local, _, domain = rule.rpartition("@")
    found_local, _, found_domain = address.rpartition("@")
    if kind is Kind.SUBDOMAINS:
        parent = domain[2:]  # the domain after "*."
        if not found_domain.endswith("." + parent):
            return False
    elif found_domain != domain:
        return False
    return _glob(local, found_local)


def _glob(pattern: str, text: str) -> bool:
    """Whether ``text`` is ``pattern`` with each * standing for any run of
    characters. Each piece between two * is taken where it first fits,
    which is right for a pattern of * alone and keeps the time linear in
    the length of ``text``."""
    if "*" not in pattern:
        return text == pattern
    first, *middle, last = pattern.split("*")
    end = len(text) - len(last)
    if end < len(first) or not text.startswith(first) or not text.endswith(last):
        return False
    position = len(first)
    for piece in middle:
        found = text.find(piece, position, end)
        if found < 0:
            return False
        position = found + len(piece)
    return True


# The fields an entry named before 2026-12-03, when categorization still
# moved mail, and what to write instead: a list that names one is refused.
GONE = {
    "by_topic": "by_topic is gone: categorization moves no mail since "
    "2026-12-03, a category chosen by its topic sets its keywords",
    "priority": "priority is gone: categorization moves no mail since "
    "2026-12-03, filing moves it by its keywords",
    "folder": "a group names a keyword, not a folder: categorization moves no "
    "mail since 2026-12-03, filing files it by the keyword",
    "move": "move is gone: categorization moves no mail since 2026-12-03, "
    "filing moves it by the keywords of then",
    "move_below": "move_below is gone: categorization moves no mail since "
    "2026-12-03, filing moves it by the keywords of then",
}
# What a category of a list of dimensions is told in place of GONE.
GONE_IN_A_CATEGORY = {
    **GONE,
    "folder": "a category names its keywords in then, not a folder: "
    "categorization moves no mail since 2026-12-03, filing files it by them",
}


def refuse_gone(value: Any, *names: str, said: Mapping[str, str] = GONE) -> None:
    """Raise a ValueError for a field of ``names`` that ``value`` still
    names, with what to write instead, as ``said`` words it, and the name
    of its entry."""
    if not isinstance(value, dict):
        return
    for name in names:
        if name in value:
            entry = value.get("name")
            where = f"{entry!r}: " if isinstance(entry, str) else ""
            raise ValueError(where + said[name])


class Entry(BaseModel):
    """What a group and a category of a chain share: a name, the senders
    that belong to it, a topic, and whether what follows from it is held."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    senders: tuple[str, ...] = ()
    hold: StrictBool = False
    # With "required" what follows is held for a mail whose sender check
    # did not pass, the words a rule of forwarding uses.
    sender_check: Literal["required", "off"] = "off"
    topic: str | None = None

    @model_serializer(mode="wrap")
    def _without_default_check(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        """The entry as read, ``sender_check`` only when it is set: so a
        list without it keeps its version."""
        found: dict[str, Any] = handler(self)
        if self.sender_check == "off":
            found.pop("sender_check", None)
        return found

    @model_validator(mode="before")
    @classmethod
    def _gone(cls, value: Any) -> Any:
        refuse_gone(value, "by_topic")
        return value

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("a name has no space at its ends")
        if value.casefold() == NONE:
            raise ValueError(
                f"a group is not named {NONE}: that is the label of a message "
                "in no group"
            )
        return value

    @field_validator("senders")
    @classmethod
    def _senders(cls, value: tuple[str, ...], info: ValidationInfo) -> tuple[str, ...]:
        found = tuple(rule.strip().lower() for rule in value)
        for number, rule in enumerate(found, start=1):
            try:
                _kind(rule)
            except ValueError as exc:
                place = _place(info.data.get("name"), number)
                raise ValueError(f"{place} {exc}") from None
        return found

    @field_validator("topic")
    @classmethod
    def _topic(cls, value: str | None, info: ValidationInfo) -> str | None:
        # The message names the group, never the topic: the owner's text.
        if value is None:
            return value
        group = info.data.get("name")
        where = f"group {group!r}: " if isinstance(group, str) else ""
        if not value or value != value.strip():
            raise ValueError(
                f"{where}a topic is not empty and has no space at its ends"
            )
        if len(value) > MAX_TOPIC:
            raise ValueError(f"{where}a topic has at most {MAX_TOPIC} characters")
        if not _one_line(value):
            raise ValueError(f"{where}a topic is one line, without control characters")
        return value

    def _check_topic(self) -> None:
        if self.topic is not None and not _one_line(self.name):
            # The name stands in one line of the prompt beside its topic.
            raise ValueError(
                f"group {self.name!r}: the name of a group with a topic is one "
                "line, without control characters"
            )


class Group(Entry):
    """One group: its name, its keyword, its senders, its topic, and
    whether its keyword is held."""

    keyword: str = Field(min_length=1, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def _no_folder(cls, value: Any) -> Any:
        refuse_gone(value, "folder")
        return value

    @field_validator("keyword")
    @classmethod
    def _keyword(cls, value: str) -> str:
        if not KEYWORD_FORM.fullmatch(value) or not value.startswith("agent-"):
            raise ValueError(
                "a keyword is agent- and lower case letters, digits and dashes"
            )
        return value

    @model_validator(mode="after")
    def _what_it_names(self) -> Group:
        if not self.senders and self.topic is None:
            raise ValueError(
                f"group {self.name!r}: a group names senders, a topic or both"
            )
        self._check_topic()
        return self


E = TypeVar("E", bound=Entry)


@dataclass(frozen=True)
class Match(Generic[E]):
    """The groups whose most specific rules match a sender: one, or more
    when the list names the sender alike in several."""

    groups: tuple[E, ...]
    kind: Kind

    @property
    def group(self) -> E | None:
        """The one group, None when several match alike."""
        return self.groups[0] if len(self.groups) == 1 else None


def check_rules(entries: Sequence[Entry]) -> None:
    """Raise a ValueError when a rule is named by two entries of which one
    has no topic, or when more than :data:`MAX_TOPICS` have a topic. A rule
    belongs to one group, or to several that each have a topic, among which
    the model chooses."""
    owners: dict[str, Entry] = {}
    for entry in entries:
        for number, rule in enumerate(entry.senders, start=1):
            first = owners.setdefault(rule, entry)
            if first.name != entry.name and (
                first.topic is None or entry.topic is None
            ):
                raise ValueError(
                    f"{_place(entry.name, number)} is named by group "
                    f"{first.name!r} as well"
                )
    if sum(entry.topic is not None for entry in entries) > MAX_TOPICS:
        raise ValueError(f"more than {MAX_TOPICS} groups have a topic")


def match_in(entries: Sequence[E], address: str | None) -> Match[E] | None:
    """The entries ``address`` belongs to by their most specific rules, or
    None when no rule matches."""
    if not address:
        return None
    found = address.strip().lower()
    if len(found) > MAX_ADDRESS:
        return None
    hits = [
        (entry, _kind(rule))
        for entry in entries
        for rule in entry.senders
        if _matches(rule, _kind(rule), found)
    ]
    if not hits:
        return None
    best = max(kind for _, kind in hits)
    top = {entry.name: entry for entry, kind in hits if kind == best}
    return Match(groups=tuple(top.values()), kind=best)


def candidates_in(entries: Sequence[E], address: str | None) -> tuple[E, ...]:
    """The entries a model chooses among for a message from ``address``.

    None when one entry matches the sender: the code decides. The entries
    that match it alike when each has a topic. None when one of them has no
    topic. Every entry with a topic, in the order of the list, when no rule
    matches."""
    found = match_in(entries, address)
    if found is None:
        return tuple(entry for entry in entries if entry.topic is not None)
    if len(found.groups) > 1 and all(g.topic is not None for g in found.groups):
        return found.groups
    return ()


class Groups(BaseModel):
    """The whole list, and whether the agent sets its own keyword on each
    message it decided."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    groups: tuple[Group, ...] = ()
    mark_done: StrictBool = False

    @field_validator("groups")
    @classmethod
    def _unique(cls, value: tuple[Group, ...]) -> tuple[Group, ...]:
        names: set[str] = set()
        keywords: dict[str, str] = {}
        for group in value:
            name, keyword = group.name.casefold(), group.keyword.casefold()
            if name in names:
                raise ValueError(f"two groups share the name {name!r}")
            if keyword in keywords:
                # The groups, not the keyword: no message names one.
                first = keywords[keyword]
                raise ValueError(f"groups {first!r} and {group.name!r} share a keyword")
            names.add(name)
            keywords[keyword] = group.name
        check_rules(value)
        return value
