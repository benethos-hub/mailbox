"""The executor and a forward sent: a draft first, then the send of that
draft through the outbox, then the keyword that says it went out. Only in
``full``, only to the addresses the agent sends to, only the draft the
agent made in ``full``, once per message, and a lost answer repeated with
the same key within 24 hours and never after."""

from __future__ import annotations

import logging
from typing import ClassVar

import pytest

from benethos_mailbox_agents.contract import Action, ActionRequest, Limits
from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.runtime import sends
from benethos_mailbox_agents.runtime.actions import Executor, Outcome

from ..agents_helpers import Wired, settings
from .actions_helpers import REF, Every

TO = ("books@example.org",)


class Sender(Every):
    limits: ClassVar[Limits] = Limits(drafts_per_day=20)

    def recipients(self) -> frozenset[str]:
        return frozenset({"books@example.org", "desk@example.org"})

    def sends_to(self) -> frozenset[str]:
        return frozenset({"books@example.org"})


def requests(*to: str, held: bool = False) -> list[ActionRequest]:
    """What forwarding asks for a rule that sends: the draft, its send and
    the keyword that says it went out."""
    addresses = to or TO
    return [
        ActionRequest(
            Action.DRAFT_FORWARD,
            REF,
            recipients=addresses,
            forward_as="inline",
            why="send",
            held=held,
        ),
        ActionRequest(
            Action.SEND_FORWARD,
            REF,
            recipients=addresses,
            forward_as="inline",
            why="send",
            held=held,
        ),
        ActionRequest(Action.ADD_KEYWORD, REF, keyword="echo", why="send", held=held),
    ]


def executor(world: Wired, stage: str = "full") -> Executor:
    return Executor(
        agent=Sender(settings(stage=stage)),
        store=world.store,
        mailbox=world.mailbox,
        now=world.clock,
    )


def jobs(world: Wired) -> list[dict[str, object]]:
    return list(world.service.outbox.jobs.values())


def keyword_set(world: Wired) -> bool:
    return any(
        "echo" in body.get("add_keywords", []) for _, body in world.service.writes()
    )


async def test_full_drafts_sends_and_marks(actions_world: Wired) -> None:
    assert await executor(actions_world)(requests()) == [Outcome.DONE] * 3

    [job] = jobs(actions_world)
    assert job["draft_id"] == "draft1"
    rows = {row.action: row for row in actions_world.store.actions(REF)}
    assert rows["draft_forward"].made == "draft1"
    send = rows["send_forward"]
    assert (send.executed, send.made, send.before) == (
        True,
        job["id"],
        {"draft": "draft1"},
    )
    assert send.argument == rows["draft_forward"].argument
    assert keyword_set(actions_world)


async def test_the_key_is_the_agents_and_the_drafts(actions_world: Wired) -> None:
    run = executor(actions_world)
    await run(requests())

    [request] = [
        r for r in actions_world.service.requests if r.url.path.endswith("/send")
    ]
    assert request.headers["Idempotency-Key"] == sends.key(run.agent, REF, "draft1")
    assert "draft1" not in request.headers["Idempotency-Key"]


async def test_suggest_drafts_and_records_the_send_and_the_keyword(
    actions_world: Wired,
) -> None:
    outcomes = await executor(actions_world, "suggest")(requests())

    assert outcomes == [Outcome.DONE, Outcome.RECORDED, Outcome.RECORDED]
    assert jobs(actions_world) == []
    assert not keyword_set(actions_world)


async def test_shadow_records_all_three(actions_world: Wired) -> None:
    assert await executor(actions_world, "shadow")(requests()) == [Outcome.RECORDED] * 3
    assert jobs(actions_world) == []
    assert [r.executed for r in actions_world.store.actions(REF)] == [False] * 3


async def test_held_records_all_three_in_full(actions_world: Wired) -> None:
    outcomes = await executor(actions_world)(requests(held=True))

    assert outcomes == [Outcome.RECORDED] * 3
    assert jobs(actions_world) == []


async def test_a_message_is_sent_once(actions_world: Wired) -> None:
    run = executor(actions_world)
    await run(requests())

    assert await run(requests()) == [Outcome.PRESENT] * 3
    assert len(jobs(actions_world)) == 1


async def test_a_draft_of_suggest_is_not_sent_in_full(
    actions_world: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    await executor(actions_world, "suggest")(requests())
    caplog.set_level(logging.INFO)

    outcomes = await executor(actions_world)(requests())

    # The draft is there, its send is not taken, and no keyword follows.
    assert outcomes == [Outcome.PRESENT, Outcome.SKIPPED]
    assert jobs(actions_world) == []
    assert not keyword_set(actions_world)
    assert "actions.not_sent" in caplog.text


async def test_a_draft_the_state_does_not_know_is_not_sent(
    actions_world: Wired,
) -> None:
    [_, send, mark] = requests()

    assert await executor(actions_world)([send, mark]) == [Outcome.SKIPPED]
    assert jobs(actions_world) == []


async def test_a_send_to_an_address_it_does_not_send_to_is_refused(
    actions_world: Wired,
) -> None:
    outcomes = await executor(actions_world)(requests("desk@example.org"))

    assert outcomes == [Outcome.DONE, Outcome.REFUSED]
    assert jobs(actions_world) == []
    assert not keyword_set(actions_world)


async def test_a_send_the_service_refuses_leaves_the_keyword_out(
    actions_world: Wired,
) -> None:
    actions_world.service.outbox.refusal = (403, "forbidden")

    outcomes = await executor(actions_world)(requests())

    assert outcomes == [Outcome.DONE, Outcome.REFUSED]
    assert not keyword_set(actions_world)
    assert [r.action for r in actions_world.store.actions(REF)] == ["draft_forward"]


async def _lost(world: Wired, monkeypatch: pytest.MonkeyPatch) -> Executor:
    """A send whose answer and its check did not come: queued in the
    outbox, recorded and not taken."""
    mailbox = world.mailbox
    real = mailbox.send_draft

    async def lost(*args: object, **kwargs: object) -> str:
        await real(*args, **kwargs)  # type: ignore[arg-type]
        raise MailboxUnavailableError("the answer did not come")

    monkeypatch.setattr(mailbox, "send_draft", lost)
    run = executor(world)
    with pytest.raises(MailboxUnavailableError):
        await run(requests())
    monkeypatch.undo()
    send = [r for r in world.store.actions(REF) if r.action == "send_forward"]
    assert [r.executed for r in send] == [False]
    return run


async def test_a_lost_answer_is_repeated_with_the_same_key(
    actions_world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await _lost(actions_world, monkeypatch)
    actions_world.clock.advance(hours=23)

    outcomes = await run(requests())

    assert outcomes == [Outcome.PRESENT, Outcome.PRESENT, Outcome.DONE]
    [job] = jobs(actions_world)
    [send] = [r for r in actions_world.store.actions(REF) if r.action == "send_forward"]
    assert (send.executed, send.made) == (True, job["id"])
    keys = {
        r.headers["Idempotency-Key"]
        for r in actions_world.service.requests
        if r.url.path.endswith("/send")
    }
    assert len(keys) == 1


async def test_a_lost_answer_older_than_a_day_is_never_repeated(
    actions_world: Wired,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run = await _lost(actions_world, monkeypatch)
    sent_before = len(
        [r for r in actions_world.service.requests if r.url.path.endswith("/send")]
    )
    actions_world.clock.advance(hours=25)

    outcomes = await run(requests())
    again = await run(requests())

    assert outcomes == again == [Outcome.PRESENT, Outcome.SKIPPED]
    sent_after = [
        r for r in actions_world.service.requests if r.url.path.endswith("/send")
    ]
    assert len(sent_after) == sent_before
    [send] = [r for r in actions_world.store.actions(REF) if r.action == "send_forward"]
    assert (send.executed, send.ended) == (False, "unknown")
    assert not keyword_set(actions_world)
    assert caplog.text.count("actions.send_ended") == 1


async def test_no_log_line_names_an_address(
    actions_world: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await executor(actions_world)(requests())
    await executor(actions_world)(requests("desk@example.org"))

    assert "example.org" not in caplog.text
