"""What ``report`` and a span say of ``categorization``: per dimension and
category what became of its messages, the senders a report names as
candidates for the list, and the dimensions of a decision.

A category counts its messages by its keywords: set, held, or recorded,
and one with nothing in ``then`` as only sorted. ``categorization`` moves
no mail since 2026-12-03. A list of groups keeps its heading
``groups:``, a list of dimensions names each dimension. See
docs/mailbox-agents/concept/agent-categorization.md.
"""

from __future__ import annotations

from collections import Counter

from benethos_mailbox_common.values import text as text_values

from ...contract import Action, Shown, TracePart
from ...records import LABEL, Decision
from .actions import Keyword
from .alike import ALIKE
from .dimensions import Category, Chain, Dimension
from .groups import NONE
from .lists import GROUP
from .plan import BY_CODE, key

__all__ = ["CANDIDATES", "FATES", "candidates", "fates", "likeness", "parts_of"]

# The senders in no group a report names at most, as candidates.
CANDIDATES = 10

# The fates in the order a line names them.
FATES = (
    "keyword set",
    "held",
    "keyword recorded",
    "only sorted",
)


def _fate(
    item: Shown, index: int, dimension: Dimension, category: Category | None
) -> str:
    """What became of a message of ``category``: its keywords set, held or
    recorded, or only sorted for one without a keyword in ``then`` and for
    one the list no longer names."""
    if category is None or not category.steps(Keyword.name):
        return "only sorted"
    # Only the category's own keywords: not the agent's, not another
    # dimension's.
    wanted = {str(step.params["target"]) for step in category.steps(Keyword.name)}
    added = [
        a.done
        for a in item.actions
        if a.action is Action.ADD_KEYWORD and a.argument in wanted
    ]
    if not added:
        return "only sorted"
    if any(added):
        return "keyword set"
    if item.decision.details.get(key(index, dimension, "hold")) == "yes":
        return "held"
    return "keyword recorded"


def _category(decision: Decision, index: int, dimension: Dimension) -> str | None:
    if index == 0:
        return decision.label
    return decision.fields.get(dimension.name)


def fates(chain: Chain, shown: list[Shown]) -> list[str]:
    """Per dimension and category what became of its messages, the
    categories in the order of their names."""
    lines: list[str] = []
    for index, dimension in enumerate(chain.dimensions):
        counted: dict[str, Counter[str]] = {}
        for item in shown:
            name = _category(item.decision, index, dimension)
            if name is None or name == NONE:
                continue
            fate = _fate(item, index, dimension, dimension.named(name))
            counted.setdefault(name, Counter())[fate] += 1
        if not counted:
            continue
        lines.append("groups:" if dimension.name == GROUP else f"{dimension.name}:")
        for name in sorted(counted):
            said = ", ".join(
                f"{counted[name][fate]} {fate}" for fate in FATES if counted[name][fate]
            )
            lines.append(f"  {name}: {said}")
    return lines


def likeness(chain: Chain, shown: list[Shown]) -> list[str]:
    """Per dimension with ``alike``: how many categories earlier decisions
    found, and of the mails the model decided all the same, how many it
    decided as the earlier decisions had."""
    lines: list[str] = []
    for index, dimension in enumerate(chain.dimensions):
        if not dimension.alike:
            continue
        found = checked = agreed = 0
        for item in shown:
            details = item.decision.details
            if details.get(key(index, dimension, "match")) == ALIKE:
                found += 1
            said = details.get(key(index, dimension, ALIKE))
            if said is not None:
                checked += 1
                agreed += said == _category(item.decision, index, dimension)
        if found or checked:
            lines.append(
                f"{dimension.name} by earlier decisions alike: {found} found, "
                f"{agreed} of {checked} checked decided alike by the model"
            )
    return lines


def _label(dimension: Dimension, name: str) -> str:
    """A category by its place in the dimension, ``label-<n>`` from 1,
    ``none`` for none, as an evaluation report names it."""
    if name == NONE:
        return NONE
    for number, category in enumerate(dimension.categories, start=1):
        if category.name == name:
            return f"label-{number}"
    return "label-0"


def parts_of(chain: Chain, decision: Decision) -> list[TracePart]:
    """A part for each dimension of ``decision`` that ran."""
    found: list[TracePart] = []
    quotes = {item.field: item.found for item in decision.evidence}
    for index, dimension in enumerate(chain.dimensions):
        name = _category(decision, index, dimension)
        if name is None:
            continue
        match = decision.details.get(key(index, dimension, "match"), "")
        field = LABEL if index == 0 else dimension.name
        attributes: dict[str, str | bool | int] = {
            "dimension": dimension.name,
            "recognizer": match,
            # The model answered none where it was given a choice.
            "source": "code"
            if match in BY_CODE
            and key(index, dimension, "among") not in decision.details
            else "model",
            "category": _label(dimension, name),
        }
        if quotes.get(field) is not None:
            attributes["quote_found"] = bool(quotes[field])
        found.append(TracePart("dimension", attributes))
    return found


def _in_no_group(decision: Decision) -> bool:
    """Whether ``decision`` left the mail in none, by topic or by earlier
    decisions alike, for a sender no rule names. A sender two groups with
    a topic name is in the list already: no candidate."""
    details = decision.details
    if details.get("match") == ALIKE:
        return decision.label == NONE and details.get("named") != "yes"
    return details.get("match") == "none" and details.get("among") != "senders"


def candidates(shown: list[Shown]) -> list[str]:
    """The senders in no category of the first dimension that wrote most
    often, as candidates for the list, and the senders left alone because
    two categories name them alike."""
    lines: list[str] = []
    unknown = Counter(
        item.sender.lower()
        for item in shown
        if item.sender and _in_no_group(item.decision)
    )
    if unknown:
        lines.append("senders in no group, candidates for the list:")
        lines += [
            f"  {sender} ({text_values.plural(count, 'message')})"
            for sender, count in unknown.most_common(CANDIDATES)
        ]
    alike = Counter(
        (item.sender.lower(), item.decision.details.get("groups", ""))
        for item in shown
        if item.sender and item.decision.details.get("match") == "ambiguous"
    )
    if alike:
        lines.append("left alone, two groups name the sender alike:")
        lines += [
            f"  {sender}: {groups} ({text_values.plural(count, 'message')})"
            for (sender, groups), count in alike.most_common()
        ]
    return lines
