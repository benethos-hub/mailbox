"""A hand-over held in ``full``, then asked again not held: the row the
hold left is no call without an answer. It keeps no end, counts as no
attempt, and the first call is attempt 1."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest

from benethos_mailbox_agents.errors import GatewayUnavailableError
from benethos_mailbox_agents.runtime.actions import Outcome

from ..agents_helpers import Wired
from .actions_helpers import REF
from .handovers_helpers import MARK, Caller, executor, hand


async def test_a_hand_over_held_then_asked_not_held_is_attempt_1(
    handing_world: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    caller = Caller(away=1)
    run = executor(handing_world, caller)
    assert await run([hand(held=True), MARK]) == [Outcome.RECORDED] * 2

    with pytest.raises(GatewayUnavailableError):
        await run([hand(), MARK])

    assert "attempt 1 of 3" in caplog.text
    assert (
        handing_world.store.attempted_since(
            "hand_over", datetime(2000, 1, 1, tzinfo=UTC)
        )
        == 1
    )
    rows = [
        (r.executed, r.held, r.ended)
        for r in handing_world.store.actions(REF)
        if r.action == "hand_over"
    ]
    assert rows == [(False, "stage", None), (False, None, "unanswered")]
