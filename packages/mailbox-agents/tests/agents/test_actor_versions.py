"""The version a decision of an actor is stored under, for each example
list: the same list keeps the same version, whatever the code reading it
looks like, so no message is taken up again by a change of the code. It
is the same before the list was prepared and after."""

from __future__ import annotations

import pytest

from benethos_mailbox_agents.agents.filing.agent import Filing
from benethos_mailbox_agents.agents.forwarding.agent import Forwarding
from benethos_mailbox_agents.agents.handover.agent import Handover
from benethos_mailbox_agents.contract import Agent

from ..agents_helpers import ROOT, settings

CONFIG = ROOT / "config" / "benethos-mailbox-agents"

# The versions of 2026-12-04, written out. That of handover is of its
# example as changed that day to leave a result out.
VERSIONS = {
    "filing": (Filing, "v1-list-0915fc9154f7"),
    "forwarding": (Forwarding, "v1-list-36ab061d3737"),
    "handover": (Handover, "v1-list-e39ab7c8810e"),
}


@pytest.mark.parametrize("name", sorted(VERSIONS))
def test_the_version_of_an_example_list_stays(name: str) -> None:
    cls, version = VERSIONS[name]
    path = CONFIG / f"{name}.example.json"
    agent: Agent = cls(settings(**{f"{name}_file": path}))

    assert agent.prompt_version == version
    agent.prepare()
    assert agent.prompt_version == version
