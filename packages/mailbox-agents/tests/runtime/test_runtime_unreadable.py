"""A mail no text can be made of: its HTML is its sender's, so it holds
up no other mail."""

from __future__ import annotations

import logging

import pytest

from benethos_mailbox_agents.contract import Route, Trigger
from benethos_mailbox_common.mail import plaintext

from ..agents_fake import wire_message
from ..agents_helpers import Wired, settings, worker
from .accounts_helpers import Waits
from .loop_helpers import MATCH, ref, state_of

HOSTILE = "<p>hostile words</p>"


@pytest.fixture(autouse=True)
def unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    whole = plaintext.mail_text

    def fails(text: str | None, html: str | None) -> str:
        if html == HOSTILE:
            raise plaintext.UnreadableError("no text can be made (IndexError)")
        return whole(text, html)

    monkeypatch.setattr(plaintext, "mail_text", fails)


async def test_it_counts_its_attempts_and_the_mail_behind_it_is_read(
    world: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    world.fake_gateway.answer(MATCH)
    run = worker(world, max_attempts=2)
    await run.run_pass()
    world.service.add(wire_message("bad", text=None, html=HOSTILE))
    world.service.add(wire_message("last", subject="Your invoice"))

    with caplog.at_level(logging.WARNING, logger="benethos_mailbox_agents"):
        await run.run_pass()
        first = world.store.message(ref("bad"))
        world.clock.advance(hours=1)
        await run.run_pass()

    assert first is not None and (first.state, first.attempts) == ("pending", 1)
    assert (state_of(world, "bad"), state_of(world, "last")) == ("failed", "done")
    said = [r.getMessage() for r in caplog.records]
    assert any("bad" in s and "MessageUnreadableError" in s for s in said)
    assert "hostile" not in " ".join(said)


async def test_an_update_of_it_is_left(world: Wired) -> None:
    class Watches(Waits):
        triggers = Trigger(routes={"message.updated": Route.OBSERVE})

    world.fake_gateway.answer(MATCH)
    run = worker(world, Watches(settings(stage="full")))
    await run.run_pass()
    world.service.add(wire_message("bad", text=None, html=HOSTILE), "message.updated")
    world.service.add(wire_message("last", subject="Your invoice"), "message.updated")

    await run.run_pass()

    assert world.store.message(ref("bad")) is None
    assert state_of(world, "last") == "done"
    assert world.store.cursor() == world.service.state
