"""A forward whose answer was lost in ``full`` after the agent ran in a
lower stage: only the row of ``full`` counts as taken. A row of
``shadow`` stays recorded, is not followed, not counted and not drafted
again."""

from __future__ import annotations

import logging

import pytest

from benethos_mailbox_agents.contract import Action
from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.runtime import sends
from benethos_mailbox_agents.runtime.actions import Outcome

from .. import agents_fake_drafts as drafts
from ..agents_fake import ACCOUNT
from ..agents_helpers import Wired
from .actions_helpers import REF
from .sends_helpers import executor, jobs, lost, metric, requests


def rows(world: Wired, action: str) -> list[tuple[str, bool, str | None, str | None]]:
    return [
        (r.stage, r.executed, r.made, r.ended)
        for r in world.store.actions(REF)
        if r.action == action
    ]


async def test_a_repeated_send_takes_only_the_row_of_full(
    actions_world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert await executor(actions_world, "shadow")(requests()) == [Outcome.RECORDED] * 3
    run = await lost(actions_world, monkeypatch)
    actions_world.clock.advance(hours=1)

    assert await run(requests()) == [Outcome.PRESENT, Outcome.PRESENT, Outcome.DONE]

    [job] = jobs(actions_world)
    assert rows(actions_world, "send_forward") == [
        ("shadow", False, None, None),
        ("full", True, job["id"], None),
    ]
    assert [s.job for s in actions_world.store.open_sends(20)] == [job["id"]]
    actions_world.service.outbox.jobs[str(job["id"])]["state"] = "sent"
    await sends.follow(
        run.agent, actions_world.store, actions_world.mailbox, run.metrics
    )
    assert metric(run.metrics, "sent") == 1


async def test_a_lost_send_older_than_a_day_ends_only_the_row_of_full(
    actions_world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    await executor(actions_world, "shadow")(requests())
    run = await lost(actions_world, monkeypatch)
    actions_world.clock.advance(hours=25)

    assert await run(requests()) == [Outcome.PRESENT, Outcome.SKIPPED]

    assert rows(actions_world, "send_forward") == [
        ("shadow", False, None, None),
        ("full", False, None, "unknown"),
    ]


async def test_a_repeated_draft_takes_only_the_row_of_its_stage(
    actions_world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A draft whose answer and its check did not come: the next pass
    finds it among the drafts."""
    await executor(actions_world, "shadow")(requests())
    mailbox = actions_world.mailbox
    real = mailbox.draft_forward

    async def lost_draft(*args: object, **kwargs: object) -> str:
        await real(*args, **kwargs)  # type: ignore[arg-type]
        raise MailboxUnavailableError("the answer did not come")

    async def no_check(*args: object, **kwargs: object) -> str | None:
        raise MailboxUnavailableError("the check did not come")

    monkeypatch.setattr(mailbox, "draft_forward", lost_draft)
    monkeypatch.setattr(mailbox, "forward_drafted", no_check)
    run = executor(actions_world)
    with pytest.raises(MailboxUnavailableError):
        await run(requests())
    monkeypatch.undo()

    assert (await run(requests()))[0] is Outcome.PRESENT

    drafted = rows(actions_world, Action.DRAFT_FORWARD.value)
    assert [(stage, executed) for stage, executed, _, _ in drafted] == [
        ("shadow", False),
        ("full", True),
    ]


async def test_a_forward_draft_of_the_owner_found_after_a_lost_answer_is_not_sent(
    actions_world: Wired,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The owner wrote a forward of the message to the same address. The
    agent's draft request got no answer, so the agent cannot tell that
    draft from its own: it stays for the owner, unsent."""
    body = {
        "to": [{"email": "books@example.org"}],
        "text": "My own note.",
        "reference": {"message_id": REF.message_id, "action": "forward"},
    }
    owners = {**drafts.draft_of(ACCOUNT, 0, body), "id": "owner1"}
    actions_world.service.messages[(ACCOUNT, "owner1")] = owners

    async def no_answer(*args: object, **kwargs: object) -> str:
        raise MailboxUnavailableError("the answer did not come")

    monkeypatch.setattr(actions_world.mailbox, "draft_forward", no_answer)
    run = executor(actions_world)
    with pytest.raises(MailboxUnavailableError):
        await run(requests())
    monkeypatch.undo()
    caplog.set_level(logging.INFO)
    caplog.clear()

    await run(requests())

    assert jobs(actions_world) == []
    assert "actions.not_sent" in caplog.text


async def test_a_lost_send_taken_again_counts_and_is_logged_as_done(
    actions_world: Wired,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run = await lost(actions_world, monkeypatch)
    actions_world.clock.advance(hours=1)
    caplog.clear()

    with caplog.at_level(logging.INFO):
        await run(requests())

    taken = run.metrics.registry.get_sample_value(
        "mailbox_agents_actions_total", {"action": "send_forward", "executed": "yes"}
    )
    assert taken == 1
    assert caplog.text.count("carried out send_forward") == 1
