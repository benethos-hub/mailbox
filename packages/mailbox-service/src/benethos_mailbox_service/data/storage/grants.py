"""The grants of a user or a role as they are read back from the store.

A rule for what may be given now is stricter than what an earlier
version stored: a recipient with a control character, or a list longer
than one may be. Such an entry must not lock out everyone who is read
beside it, so it is left out, never so that a grant gives more by it: a
grant that sends to no one of its recipients left sends to nobody, and
one whose folders are all gone is left out as a whole. The store keeps
what it holds until the user or the role is saved, for whatever change:
the grants are written as they were read then.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Literal

from pydantic import ValidationError

from ..models import (
    MOST_ACCOUNTS,
    MOST_FOLDERS,
    MOST_RECIPIENTS,
    MOST_RIGHTS,
    Grant,
)

# What holds grants.
Holder = Literal["user", "role"]

_LISTS = {
    "accounts": MOST_ACCOUNTS,
    "allow": MOST_RIGHTS,
    "recipients": MOST_RECIPIENTS,
    "folders": MOST_FOLDERS,
}


class GrantReader:
    """Reads stored grants, and tells once of each user or role some
    entry of whose grants is left out."""

    def __init__(self) -> None:
        self._told: set[tuple[Holder, str]] = set()
        self._report: Callable[[Holder, str], None] | None = None

    def watch(self, report: Callable[[Holder, str], None]) -> None:
        """``report`` hears of each holder whose grants are read in part,
        once while the service runs."""
        self._report = report

    def read(self, holder: Holder, holder_id: str, raw: str) -> list[Grant]:
        stored: list[Any] = json.loads(raw)
        try:
            return [Grant.model_validate(each) for each in stored]
        except ValidationError:
            pass
        kept = [grant for each in stored if (grant := _in_part(each)) is not None]
        told = (holder, holder_id)
        if self._report is not None and told not in self._told:
            self._told.add(told)
            self._report(holder, holder_id)
        return kept


def _in_part(stored: Any) -> Grant | None:
    """The grant without the entries the rules refuse, None where nothing
    is left it could give, or something else of it cannot be read."""
    if not isinstance(stored, dict):
        return None
    kept = dict(stored)
    for name, most in _LISTS.items():
        entries = kept.get(name)
        if isinstance(entries, list):
            kept[name] = [entry for entry in entries if _holds(name, entry)][:most]
    if stored.get("folders") is not None and not kept["folders"]:
        # Without a folder left the grant would reach every one.
        return None
    try:
        return Grant.model_validate(kept)
    except ValidationError:
        return None


def _holds(name: str, entry: object) -> bool:
    """Whether the list ``name`` of a grant may hold ``entry``."""
    try:
        Grant.model_validate({"accounts": [], "allow": [], name: [entry]})
    except ValidationError:
        return False
    return True
