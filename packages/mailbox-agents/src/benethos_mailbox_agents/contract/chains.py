"""Agents that hand a message on by keywords, read together: a circle
among them, a keyword one of them waits for that none of them sets, and
a rule that sends the result of another agent without waiting for a
keyword of it. From what every agent answers, :meth:`Agent.keywords`,
:meth:`Agent.waiting` and :meth:`Agent.hands_over`, with no code per
agent. See docs/mailbox-agents/concept/chains.md.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass

from .agent import Agent
from .waiting import waits_for

__all__ = ["ChainFound", "chain_problems", "circles", "too_early", "unset"]


@dataclass(frozen=True, slots=True)
class ChainFound:
    """What ``check`` says of several agents together: a line for each
    circle, a problem, and a note for each keyword one waits for that none
    of them sets, which a person may still set by hand, and for each rule
    that sends a result before it can be there."""

    circles: tuple[str, ...]
    notes: tuple[str, ...]


def circles(
    sets: Mapping[str, Collection[str]], waits: Mapping[str, Callable[[str], bool]]
) -> list[list[str]]:
    """The circles among several agents or instances, each by its name:
    one sets a keyword another waits for, and so on back to the first.
    ``sets`` names the keywords each may set, ``waits`` whether each waits
    for a keyword. Each circle once, from the one first in ``sets``."""
    after = {
        name: [other for other in sets if any(waits[other](k) for k in found)]
        for name, found in sets.items()
    }
    found_circles: list[list[str]] = []
    seen: set[frozenset[str]] = set()

    def walk(path: list[str]) -> None:
        for other in after[path[-1]]:
            if other == path[0]:
                key = frozenset(path)
                if key not in seen:
                    seen.add(key)
                    found_circles.append([*path, other])
            elif other not in path:
                walk([*path, other])

    for name in sets:
        walk([name])
    return found_circles


def unset(
    sets: Mapping[str, Collection[str]], waiting: Mapping[str, Collection[str]]
) -> list[tuple[str, str]]:
    """Each pattern one waits for that matches no keyword of ``sets``, as
    the name of the one that waits and the pattern."""
    every = {keyword for found in sets.values() for keyword in found}
    return [
        (name, pattern)
        for name, patterns in waiting.items()
        for pattern in patterns
        if not any(waits_for([pattern], keyword) for keyword in every)
    ]


def too_early(
    sets: Mapping[str, Collection[str]], agents: Mapping[str, Agent]
) -> list[tuple[str, str]]:
    """Each result a rule sends along of an agent named among ``sets``
    without waiting for a keyword that agent sets, as the name of the one
    that sends and the label of the result: it may go before the result
    is there."""
    found: list[tuple[str, str]] = []
    for name, agent in agents.items():
        for rule in agent.hands_over():
            carried = {keyword.casefold() for keyword in rule.keywords}
            for label in rule.results:
                signs = {keyword.casefold() for keyword in sets.get(label, ())}
                if label in sets and not carried & signs:
                    found.append((name, label))
    return list(dict.fromkeys(found))


def chain_problems(agents: Mapping[str, Agent]) -> ChainFound:
    """What ``check`` says of several agents together, each prepared and
    by its label."""
    sets = {name: agent.keywords() for name, agent in agents.items()}
    waits = {name: agent.waits_for for name, agent in agents.items()}
    waiting = {name: agent.waiting() for name, agent in agents.items()}
    return ChainFound(
        circles=tuple(
            "a circle: " + " -> ".join(found) for found in circles(sets, waits)
        ),
        notes=tuple(
            f"{name} waits for {pattern}, which none of the agents named sets"
            for name, pattern in unset(sets, waiting)
        )
        + tuple(
            f"{name} sends the result of {label} without waiting for a "
            f"keyword {label} sets"
            for name, label in too_early(sets, agents)
        ),
    )
