"""What the agents of this version declare of themselves, for the pages:
their kind, what they do, and which of their decisions ask something of
the owner."""

from __future__ import annotations

import functools
from dataclasses import dataclass

from ..contract import Actor, discover

__all__ = ["Wants", "kinds", "wants"]


@functools.cache
def kinds() -> dict[str, tuple[str, str]]:
    """The kind and the description of each agent this version knows."""
    return {
        name: ("actor" if issubclass(cls, Actor) else "classifier", cls.description)
        for name, cls in discover().items()
    }


@dataclass(frozen=True, slots=True)
class Wants:
    """What an agent declares of the owner: the labels of a decision that
    ask something of the owner, and the field that says by when, if any."""

    labels: frozenset[str]
    due: str | None


@functools.cache
def wants(agent: str) -> Wants | None:
    """What agent ``agent`` declares of the owner, or None when it declares
    nothing or this version does not know it."""
    cls = discover().get(agent)
    if cls is None or not cls.wants_owner:
        return None
    return Wants(cls.wants_owner, cls.due_field)
