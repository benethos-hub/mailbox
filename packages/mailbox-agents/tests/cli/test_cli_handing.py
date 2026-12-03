"""What a session hands the worker of an agent that hands messages to
other agents: the gateway and the results of the other agents, read
where the settings say the states lie."""

from __future__ import annotations

import json
from pathlib import Path

from benethos_mailbox_agents.agents.handover.agent import Handover
from benethos_mailbox_agents.cli.session import handing_for
from benethos_mailbox_agents.llm.gateway import Gateway
from benethos_mailbox_agents.runtime.model import NoModel
from benethos_mailbox_agents.store import Results

from ..agents_helpers import Echo, settings


def _handover(tmp_path: Path) -> Handover:
    path = tmp_path / "handover.json"
    rules = [{"keywords": ["agent-invoice"], "to": "bookkeeper"}]
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    found = Handover(settings(handover_file=path, data_dir=tmp_path, max_attempts=4))
    found.prepare()
    return found


async def test_an_agent_that_hands_on_gets_the_gateway_and_the_results(
    tmp_path: Path,
) -> None:
    found = _handover(tmp_path)
    async with Gateway("https://gateway.example.test/v1", "k", "", timeout=5) as gw:
        handing = handing_for(found, found.settings, gw)

    assert handing is not None
    assert handing.caller is gw and handing.attempts == 4
    assert isinstance(handing.results, Results)


async def test_any_other_agent_gets_none(tmp_path: Path) -> None:
    echo = Echo(settings())
    async with Gateway("https://gateway.example.test/v1", "k", "m", timeout=5) as gw:
        assert handing_for(echo, echo.settings, gw) is None
    found = _handover(tmp_path)
    assert handing_for(found, found.settings, NoModel()) is None
