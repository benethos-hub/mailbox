"""``check`` across agents: several agents, each with its settings file,
read together for a circle and for a keyword one waits for that none of
them sets. See docs/mailbox-agents/concept/categorization-chain.md,
section 8."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..contract import Agent, chain_problems, load_agent
from ..errors import ConfigError
from ..settings import load_settings
from .status import say

__all__ = ["check_agents"]


def check_agents(items: Sequence[str]) -> int:
    """0 when the agents of ``items``, each ``agent=file`` or
    ``agent/instance=file`` with the settings file it runs with, set off no
    circle, 1 with a line per circle when they do. A keyword one waits for
    that none of them sets is a note: a person may set it by hand."""
    agents: dict[str, Agent] = {}
    for item in items:
        label, sep, path = item.partition("=")
        name, _, instance = label.partition("/")
        if not sep or not name or not path:
            raise ConfigError(f"{item!r} is not agent=file or agent/instance=file")
        overrides = {"instance": instance} if instance else {}
        found = load_agent(name)(load_settings(Path(path), **overrides))
        found.prepare()
        if found.label in agents:
            raise ConfigError(f"{found.label} is named twice")
        agents[found.label] = found
    said = chain_problems(agents)
    for line in said.circles:
        say(line)
    for note in said.notes:
        say(f"note: {note}")
    if not said.circles:
        say(f"{len(agents)} agents, no circle found")
    return 1 if said.circles else 0
