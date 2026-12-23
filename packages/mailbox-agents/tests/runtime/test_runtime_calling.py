"""The decision stored for a message, the one rule for the worker and for
a peer that asks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.records import Decision, MailMessage, StepResult
from benethos_mailbox_agents.runtime.calling import stored_decision

from ..agents_fake import ACCOUNT, wire_message
from ..agents_helpers import Echo, Wired, settings, wired
from .loop_helpers import ref


class Refreshes(Echo):
    """An agent that works out anew what code decides."""

    def refresh(self, stored: Decision, message: MailMessage) -> Decision:
        return stored.model_copy(update={"fields": {"subject": message.subject}})


async def _kept(world: Wired, result: dict[str, Any]) -> Decision | None:
    world.service.add(wire_message("m1", subject="Now"))
    world.store.add_step(
        ref("m1"),
        StepResult(
            step="decision", prompt_version="p1", result=result, at=world.clock()
        ),
        "alias",
    )
    message = await world.mailbox.message(ref("m1"))
    assert message.ref.account_id == ACCOUNT
    agent = Refreshes(settings())
    # Another model or prompt version has no decision of this one.
    assert stored_decision(agent, world.store, message, "other") is None
    return stored_decision(agent, world.store, message, "alias")


async def test_a_stored_decision_is_the_agents_for_the_message_now(
    tmp_path: Path,
) -> None:
    async with wired(tmp_path) as world:
        found = await _kept(world, {"label": "match", "source": "model"})

    assert found is not None
    assert (found.label, found.fields) == ("match", {"subject": "Now"})


@pytest.mark.parametrize(
    "result",
    [{"gone_field": "x"}, {"label": "match", "source": "model", "mood": "calm"}],
    ids=["another shape", "a field too many"],
)
async def test_a_decision_in_a_shape_not_read_counts_as_none(
    tmp_path: Path, result: dict[str, Any]
) -> None:
    async with wired(tmp_path) as world:
        assert await _kept(world, result) is None
