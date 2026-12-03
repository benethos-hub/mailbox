"""The executor and a forward sent: a draft first, then the send of that
draft through the outbox, then the keyword that says it went out. Only in
``full``, only to the addresses the agent sends to, only the draft the
agent made in ``full``, once per message, and a lost answer repeated with
the same key within 24 hours and never after."""

from __future__ import annotations

import asyncio
import logging
from typing import ClassVar

import pytest

from benethos_mailbox_agents.contract import Action, ActionRequest, Limits
from benethos_mailbox_agents.errors import MailboxUnavailableError, SendGrantError
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime import sends
from benethos_mailbox_agents.runtime.actions import Executor, Outcome
from benethos_mailbox_agents.runtime.metrics import Metrics

from ..agents_fake import ACCOUNT
from ..agents_helpers import Wired, settings, worker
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


# -- the grant before a pass -------------------------------------------------------

GOOD = {
    "operations": ["create_draft", "send_draft", "list_outbox", "update_message"],
    "sending": [{"recipients": ["Books@example.org"], "max_sends_per_day": 5}],
    "capabilities": ["drafts", "keywords", "sender_check"],
}


def rights(**changed: object) -> dict[str, object]:
    return {**GOOD, **changed}


def me_asked(world: Wired) -> int:
    return sum(1 for r in world.service.requests if r.url.path == "/v1/me")


async def test_a_narrowed_grant_lets_it_send(actions_world: Wired) -> None:
    actions_world.service.me_accounts[ACCOUNT] = rights()

    await sends.ensure_narrowed(
        Sender(settings(stage="full")), actions_world.mailbox, set()
    )


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        (
            {"operations": ["create_draft", "send_draft"]},
            "lacks list_outbox, update_message",
        ),
        ({"sending": []}, "no grant allows sending"),
        ({"sending": [{"recipients": None, "max_sends_per_day": 5}]}, "to anyone"),
        (
            {"sending": [{"recipients": ["*@example.org"], "max_sends_per_day": 5}]},
            "a pattern of addresses",
        ),
        (
            {
                "sending": [
                    {
                        "recipients": ["books@example.org", "other@example.org"],
                        "max_sends_per_day": 5,
                    }
                ]
            },
            "an address no rule sends to",
        ),
        (
            {
                "sending": [
                    {"recipients": ["books@example.org"], "max_sends_per_day": None}
                ]
            },
            "no number of sends a day",
        ),
        ({"capabilities": ["keywords", "sender_check"]}, "keeps no drafts"),
    ],
    ids=["rights", "no-grant", "anyone", "pattern", "stranger", "no-limit", "drafts"],
)
async def test_each_lack_ends_with_a_send_grant_error(
    actions_world: Wired, changed: dict[str, object], said: str
) -> None:
    actions_world.service.me_accounts[ACCOUNT] = rights(**changed)

    with pytest.raises(SendGrantError) as found:
        await sends.ensure_narrowed(
            Sender(settings(stage="full")), actions_world.mailbox, set()
        )

    assert said in found.value.message
    assert ACCOUNT in found.value.message
    assert "example.org" not in found.value.message


class Wider(Sender):
    def sends_to(self) -> frozenset[str]:
        return frozenset({"books@example.org", "desk@example.org"})


async def test_an_address_of_a_rule_in_no_grant_ends_it(actions_world: Wired) -> None:
    actions_world.service.me_accounts[ACCOUNT] = rights()

    with pytest.raises(SendGrantError, match="in no grant"):
        await sends.ensure_narrowed(
            Wider(settings(stage="full")), actions_world.mailbox, set()
        )


@pytest.mark.parametrize("stage", ["shadow", "suggest"])
async def test_below_full_the_grant_is_not_asked(
    actions_world: Wired, stage: str
) -> None:
    await sends.ensure_narrowed(
        Sender(settings(stage=stage)), actions_world.mailbox, set()
    )

    assert me_asked(actions_world) == 0


async def test_an_agent_that_sends_nothing_does_not_ask(actions_world: Wired) -> None:
    await sends.ensure_narrowed(
        Every(settings(stage="full")), actions_world.mailbox, set()
    )

    assert me_asked(actions_world) == 0


async def test_an_account_without_a_sender_check_is_said_once(
    actions_world: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    actions_world.service.me_accounts[ACCOUNT] = rights(
        capabilities=["drafts", "keywords"]
    )
    warned: set[str] = set()
    agent = Sender(settings(stage="full"))

    await sends.ensure_narrowed(agent, actions_world.mailbox, warned)
    await sends.ensure_narrowed(agent, actions_world.mailbox, warned)

    assert caplog.text.count("actions.no_sender_check") == 1
    assert "authserv_id" in caplog.text


async def test_a_grant_too_wide_ends_the_loop_and_the_backfill(
    actions_world: Wired,
) -> None:
    actions_world.service.me_accounts[ACCOUNT] = rights(sending=[])
    run = worker(actions_world, Sender(settings(stage="full")))

    with pytest.raises(SendGrantError):
        await asyncio.wait_for(run.run(asyncio.Event()), timeout=5)
    with pytest.raises(SendGrantError):
        await run.backfill(30)


# -- the end of a send ---------------------------------------------------------------


async def _sent(world: Wired) -> tuple[Executor, str]:
    """A forward sent in full: its job, still queued."""
    run = executor(world)
    await run(requests())
    [job] = jobs(world)
    return run, str(job["id"])


def _metric(metrics: Metrics, outcome: str) -> float:
    found = metrics.registry.get_sample_value(
        "mailbox_agents_sends_total", {"outcome": outcome}
    )
    return float(found or 0)


@pytest.mark.parametrize("state", ["sent", "failed", "unknown", "cancelled"])
async def test_an_end_the_outbox_names_is_kept_counted_and_logged(
    actions_world: Wired, caplog: pytest.LogCaptureFixture, state: str
) -> None:
    run, job = await _sent(actions_world)
    actions_world.service.outbox.jobs[job]["state"] = state
    caplog.set_level(logging.INFO)
    caplog.clear()

    await sends.follow(
        run.agent, actions_world.store, actions_world.mailbox, run.metrics
    )

    [send] = [r for r in actions_world.store.actions(REF) if r.action == "send_forward"]
    assert send.ended == state
    assert actions_world.store.open_sends(20) == []
    assert _metric(run.metrics, state) == 1
    line = "actions.sent" if state == "sent" else "actions.send_ended"
    assert line in caplog.text
    assert "example.org" not in caplog.text


@pytest.mark.parametrize("state", ["queued", "sending", "copying"])
async def test_a_job_that_waits_stays_open(actions_world: Wired, state: str) -> None:
    run, job = await _sent(actions_world)
    actions_world.service.outbox.jobs[job]["state"] = state

    await sends.follow(
        run.agent, actions_world.store, actions_world.mailbox, run.metrics
    )

    assert [s.job for s in actions_world.store.open_sends(20)] == [job]


async def test_a_job_the_service_no_longer_knows_is_gone(actions_world: Wired) -> None:
    run, job = await _sent(actions_world)
    del actions_world.service.outbox.jobs[job]

    await sends.follow(
        run.agent, actions_world.store, actions_world.mailbox, run.metrics
    )

    [send] = [r for r in actions_world.store.actions(REF) if r.action == "send_forward"]
    assert send.ended == "gone"


async def test_a_service_away_ends_the_step_without_a_word(
    actions_world: Wired, caplog: pytest.LogCaptureFixture
) -> None:
    run, job = await _sent(actions_world)
    actions_world.service.down = True
    caplog.set_level(logging.DEBUG)
    caplog.clear()

    await sends.follow(
        run.agent, actions_world.store, actions_world.mailbox, run.metrics
    )

    assert [s.job for s in actions_world.store.open_sends(20)] == [job]
    assert "actions." not in caplog.text


async def test_at_most_twenty_jobs_are_read_in_one_pass(actions_world: Wired) -> None:
    store = actions_world.store
    for number in range(25):
        row = store.add_action(
            MessageRef(account_id=ACCOUNT, message_id=f"m{number}"),
            action="send_forward",
            argument="inline:books@example.org",
            before={},
            stage="full",
            executed=False,
            now=actions_world.clock(),
        )
        store.mark_action_executed(row, made=f"job{number}")
    run = executor(actions_world)

    await sends.follow(run.agent, store, actions_world.mailbox, run.metrics)

    asked = [r for r in actions_world.service.requests if "/outbox/" in r.url.path]
    assert len(asked) == sends.FOLLOWED == 20
    # Unknown to the fake outbox: each of the twenty ended as gone.
    assert len(store.open_sends(30)) == 5
