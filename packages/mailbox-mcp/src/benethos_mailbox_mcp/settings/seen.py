"""Which settings are set at all, in the environment or the settings
file, by their names: for a program to refuse the settings of another,
and to find ``MAILBOX_MCP_CALLERS``, which chose the way before each way
became a program. No value leaves this module but that one, which names
a way and is no secret."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import Field, create_model

from benethos_mailbox_common.settings import files

from .config import PREFIX, SERVICE

# The setting that named the way, before the programs.
CALLERS = "callers"


class _Raw(files.FileSettings):
    """Settings read as they are written, none checked."""

    model_config = {
        "env_prefix": PREFIX,
        "env_ignore_empty": True,
        "populate_by_name": True,
    }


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
    wanted = {*names, CALLERS}
    fields: dict[str, Any] = {
        name: (str | None, Field(default=None, alias=SERVICE.get(name)))
        for name in wanted
    }
    raw = files.load(create_model("Raw", __base__=_Raw, **fields), env_file)
    found = {name for name in names if getattr(raw, name) is not None}
    callers = getattr(raw, CALLERS)
    return Seen(frozenset(found), callers.strip() if callers else None)
