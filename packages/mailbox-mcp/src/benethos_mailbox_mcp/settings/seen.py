"""Which settings are set at all, in the environment or the settings
file, by their names: for a program to refuse the settings of another,
and to find ``MAILBOX_MCP_CALLERS``, which chose the way before each way
became a program. No value leaves this module but that one, which names
a way and is no secret."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from .config import written

# The setting that named the way, before the programs.
CALLERS = "callers"


@dataclass(frozen=True, slots=True)
class Seen:
    """The settings of ``names`` that are set, and the way
    ``MAILBOX_MCP_CALLERS`` names, if it is set."""

    names: frozenset[str] = frozenset()
    callers: str | None = None


def seen(names: Collection[str], env_file: Path | None) -> Seen:
    """Which of the settings ``names``, by their fields, are set in the
    environment or in ``env_file``, and the value of
    ``MAILBOX_MCP_CALLERS``."""
    found = dict(written({*names, CALLERS}, env_file))
    callers = found.pop(CALLERS)
    return Seen(
        frozenset(name for name, value in found.items() if value is not None),
        callers.strip() if callers else None,
    )
