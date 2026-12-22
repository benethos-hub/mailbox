"""What a save of several settings writes (docs/mailbox-service/concept/settings.md
7.10): the value each takes, held to the checks of the start as a whole,
and the rows of the store. A setting that adds to the configuration
keeps the entries it names and stores the ones added alone. A setting
back to its default leaves the store, so a default a later version
changes arrives."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection
from typing import Any

from ...config import Settings
from ...data.storage import StoredSetting
from ...errors import BadRequestError
from .register import ENTRIES
from .values import IN_STEP, as_json, default_of, entries

# The settings with ``values`` held to the checks.
Check = Callable[[dict[str, Any]], Settings]
# A row of the store: its name, its value as JSON or None, its origin.
Row = Callable[[str, str | None, str], StoredSetting]


def planned(
    start: Settings,
    values: dict[str, Any],
    resets: Collection[str],
    check: Check,
    row: Row,
) -> tuple[Settings, list[StoredSetting]]:
    """The settings after ``values`` are set and ``resets`` are back to
    their default, checked as a whole, and the rows that write them."""
    whole: dict[str, Any] = {}
    stored: dict[str, str] = {}
    for name in [*values, *resets]:
        if name in IN_STEP:
            raise BadRequestError(f"{name} changes with the app of its provider")
    for name, value in values.items():
        if not ENTRIES[name].adds:
            whole[name] = value
            continue
        fixed = list(getattr(start, name))
        added = entries(value)
        named = [entry for entry in added if entry in fixed]
        if named:
            raise BadRequestError(
                f"{name}: the configuration names {named[0]} already", name
            )
        whole[name] = fixed + added
        stored[name] = json.dumps(list(dict.fromkeys(added)))
    for name in resets:
        adds = ENTRIES[name].adds
        whole[name] = list(getattr(start, name)) if adds else default_of(name)
    held = check(whole)
    for name in values:
        kept = getattr(held, name)
        if isinstance(kept, list) and len(kept) < len(whole[name]):
            raise BadRequestError(f"{name} names an entry twice", name)
    rows = [
        row(
            name,
            stored.get(name) or json.dumps(as_json(getattr(held, name))),
            "changed",
        )
        for name in values
    ]
    rows += [row(name, None, "default") for name in resets]
    return held, rows
