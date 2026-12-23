"""What ``FakeGraph`` makes of a ``$filter``: each clause the adapter
sends is applied. One it does not know fails the test that sent it, where
one passed over would answer every message."""

from __future__ import annotations

import operator
import re
from collections.abc import Callable
from typing import Any

_CLAUSE = re.compile(r"(\S+) (eq|ne|ge|lt) ('(?:[^']|'')*'|[^\s']+)")
_COMPARE: dict[str, Callable[[Any, Any], bool]] = {
    "eq": operator.eq,
    "ne": operator.ne,
    "ge": operator.ge,
    "lt": operator.lt,
}
_FIELDS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "isRead": lambda m: str(m["isRead"]).lower(),
    "flag/flagStatus": lambda m: m["flag"]["flagStatus"],
    "hasAttachments": lambda m: str(m["hasAttachments"]).lower(),
    "receivedDateTime": lambda m: m["receivedDateTime"],
    "internetMessageId": lambda m: m["internetMessageId"],
    "conversationId": lambda m: m["conversationId"],
}


def filtered(found: list[dict[str, Any]], asked: str) -> list[dict[str, Any]]:
    """The messages of ``found`` that ``asked``, a ``$filter``, keeps."""
    clauses = [m.groups() for m in _CLAUSE.finditer(asked)]
    known = " and ".join(" ".join(c) for c in clauses) == asked
    assert known and all(name in _FIELDS for name, _, _ in clauses), (
        f"the fake does not know this filter: {asked}"
    )
    return [m for m in found if all(_holds(m, *clause) for clause in clauses)]


def _holds(message: dict[str, Any], name: str, compare: str, value: str) -> bool:
    wanted = value[1:-1].replace("''", "'") if value.startswith("'") else value
    return _COMPARE[compare](_FIELDS[name](message), wanted)
