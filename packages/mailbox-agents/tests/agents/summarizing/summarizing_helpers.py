"""What the tests of summarizing share: the invented mail, an answer of
the form card, and the agent as the runtime starts it."""

from __future__ import annotations

import copy
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.agents.summarizing.schema import CARD

from ...agents_fake import invented
from ...agents_helpers import Wired, settings, wired

MESSAGES = {m["id"]: m for m in invented("invented-summarizing.json")}


def card(label: str, quote: str, **fields: tuple[str, str]) -> dict[str, Any]:
    """An answer of the form card: the label, and each field as value and
    quote, or null."""
    found: dict[str, Any] = {"label": label, "quote": quote}
    for name in CARD:
        given = fields.get(name)
        found[name] = None if given is None else {"value": given[0], "quote": given[1]}
    return found


def agent(stage: str = "full", **values: Any) -> Summarizing:
    """The agent as the runtime starts it, prepared."""
    found = Summarizing(
        settings(stage=stage, **{"summarizing_min_characters": 0, **values})
    )
    found.prepare()
    return found


@asynccontextmanager
async def filled(tmp_path: Path) -> AsyncIterator[Wired]:
    """The fakes with the invented mail of summarizing, a copy each."""
    async with wired(tmp_path) as found:
        for message in MESSAGES.values():
            found.service.add(copy.deepcopy(message), change=None)
        yield found
