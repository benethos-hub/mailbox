"""A forward held in ``full``, then asked again not held: the rows the
hold left are no sends whose answer was lost. The forward is drafted,
sent once and marked, within a day of the hold and after it."""

from __future__ import annotations

import logging

import pytest

from benethos_mailbox_agents.runtime.actions import Outcome

from ..agents_helpers import Wired
from .actions_helpers import REF
from .sends_helpers import executor, jobs, keyword_set, requests


@pytest.mark.parametrize("hours", [1, 25])
async def test_a_forward_held_then_asked_not_held_is_sent_once(
    actions_world: Wired, caplog: pytest.LogCaptureFixture, hours: int
) -> None:
    caplog.set_level(logging.INFO)
    run = executor(actions_world)
    assert await run(requests(held=True)) == [Outcome.RECORDED] * 3
    actions_world.clock.advance(hours=hours)

    assert await run(requests()) == [Outcome.DONE] * 3

    assert len(jobs(actions_world)) == 1
    assert keyword_set(actions_world)
    assert "send_ended" not in caplog.text
    held = [
        (r.executed, r.held, r.ended)
        for r in actions_world.store.actions(REF)
        if r.action == "send_forward"
    ]
    assert held == [(False, "stage", None), (True, None, None)]
