"""The executor and a message handed to another agent: only in ``full``,
only to a target and with results the agent names, for keywords the
message carries, once per message and target, at most the hand-overs of
the day, the message built by the runtime, and a call without an answer
asked again under the same id until it ends ``unknown``."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

import pytest

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
    HandOverRule,
    Limits,
)
from benethos_mailbox_agents.errors import GatewayUnavailableError
from benethos_mailbox_agents.llm.gateway import Handed
from benethos_mailbox_agents.records import Classified, MessageRef
from benethos_mailbox_agents.runtime import handovers
from benethos_mailbox_agents.runtime.actions import Executor, Outcome
from benethos_mailbox_agents.store import NOT_DECIDED, Result

from ..agents_fake import wire_message
from ..agents_helpers import Wired, settings, wired
from .actions_helpers import REF, Every

SIGN = "agent-invoice"
TOLD = Classified(
    agent="summarizing",
    version="v1-card-message",
    label="asks",
    source="model",
    fields={"gist": "an offer"},
    found={"label": True, "gist": True},
)


class Hander(Every):
    limits: ClassVar[Limits] = Limits(hand_overs_per_day=2)

    def hands_over(self) -> tuple[HandOverRule, ...]:
        return (
            HandOverRule((SIGN,), "bookkeeper", ("summarizing",)),
            HandOverRule((SIGN,), "bookkeeper", ("categorization/books",)),
            HandOverRule((SIGN,), "archive"),
        )


@dataclass
class Caller:
    """The gateway as the other agent answers: accepts, refuses, or gives
    no answer for as many calls as ``away`` says."""

    answer: Handed = field(
        default_factory=lambda: Handed(accepted=True, made="their-1")
    )
    away: int = 0
    calls: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)

    async def hand_over(
        self, target: str, message_id: str, data: dict[str, Any]
    ) -> Handed:
        self.calls.append((target, message_id, data))
        if self.away:
            self.away -= 1
            raise GatewayUnavailableError("no answer")
        return self.answer


class Told:
    """The results of the other agents: summarizing decided, the books
    instance did not."""

    def result(self, label: str, ref: MessageRef) -> Result:
        if label == "summarizing":
            return Result(label, told=TOLD)
        return Result(label, missing=NOT_DECIDED)


@pytest.fixture
async def handing_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with wired(tmp_path) as found:
        found.service.add(wire_message("m1", keywords=["$seen", SIGN]))
        yield found


def executor(handing_world: Wired, caller: Caller, stage: str = "full") -> Executor:
    return Executor(
        agent=Hander(settings(stage=stage)),
        store=handing_world.store,
        mailbox=handing_world.mailbox,
        now=handing_world.clock,
        handing=handovers.Handing(caller=caller, results=Told(), attempts=3),
    )


def hand(
    target: str = "bookkeeper",
    results: tuple[str, ...] = ("summarizing",),
    **values: Any,
) -> ActionRequest:
    return ActionRequest(
        Action.HAND_OVER,
        REF,
        target=target,
        results=results,
        matched=(SIGN,),
        why="rule",
        **values,
    )


MARK = ActionRequest(Action.ADD_KEYWORD, REF, keyword="echo", why="rule")


def marked(handing_world: Wired) -> bool:
    return any(
        "echo" in body.get("add_keywords", [])
        for _, body in handing_world.service.writes()
    )


async def test_full_hands_on_and_marks(handing_world: Wired) -> None:
    caller = Caller()
    run = executor(handing_world, caller)

    assert await run([hand(results=("summarizing", "categorization/books")), MARK]) == [
        Outcome.DONE,
        Outcome.DONE,
    ]

    [(target, key, data)] = caller.calls
    assert target == "bookkeeper"
    assert key == handovers.message_id(run.agent, REF, "bookkeeper")
    assert data == {
        "account_id": REF.account_id,
        "message_id": "m1",
        "keywords": [SIGN],
        "results": [
            TOLD.model_dump(mode="json"),
            {"agent": "categorization/books", "missing": NOT_DECIDED},
        ],
    }
    [row] = [r for r in handing_world.store.actions(REF) if r.action == "hand_over"]
    assert (row.argument, row.executed, row.made) == ("bookkeeper", True, "their-1")
    assert row.before == {"results": ["summarizing", "categorization/books"]}
    assert marked(handing_world)


async def test_the_id_names_nothing_of_the_message(handing_world: Wired) -> None:
    run = executor(handing_world, Caller())

    key = handovers.message_id(run.agent, REF, "bookkeeper")

    assert key.startswith("agents-") and "m1" not in key and "bookkeeper" not in key
    assert key != handovers.message_id(run.agent, REF, "archive")


@pytest.mark.parametrize("stage", ["shadow", "suggest"])
async def test_shadow_and_suggest_record_only(handing_world: Wired, stage: str) -> None:
    caller = Caller()

    outcomes = await executor(handing_world, caller, stage)([hand(), MARK])

    assert outcomes == [Outcome.RECORDED, Outcome.RECORDED]
    assert caller.calls == [] and not marked(handing_world)


async def test_held_records_only_in_full(handing_world: Wired) -> None:
    caller = Caller()

    assert (
        await executor(handing_world, caller)([hand(held=True), MARK])
        == [Outcome.RECORDED] * 2
    )
    assert caller.calls == []


@pytest.mark.parametrize(
    "request_",
    [
        hand(target="elsewhere"),
        hand(target=None),
        hand(results=("inquiries",)),
        hand(target="archive", results=("summarizing",)),
        ActionRequest(Action.HAND_OVER, REF, target="bookkeeper", why="rule"),
        ActionRequest(
            Action.HAND_OVER, REF, target="bookkeeper", matched=("agent-other",)
        ),
    ],
)
async def test_what_the_agent_does_not_name_is_refused(
    handing_world: Wired, request_: ActionRequest
) -> None:
    caller = Caller()

    assert await executor(handing_world, caller)([request_, MARK]) == [Outcome.REFUSED]
    assert caller.calls == [] and not marked(handing_world)


async def test_an_agent_that_reaches_no_other_agent_is_refused(
    handing_world: Wired,
) -> None:
    run = Executor(
        agent=Hander(settings(stage="full")),
        store=handing_world.store,
        mailbox=handing_world.mailbox,
        now=handing_world.clock,
    )

    assert await run([hand()]) == [Outcome.REFUSED]


async def test_once_per_message_and_target(handing_world: Wired) -> None:
    caller = Caller()
    run = executor(handing_world, caller)
    await run([hand()])

    assert await run([hand()]) == [Outcome.PRESENT]
    assert await run([hand(target="archive", results=())]) == [Outcome.DONE]
    assert [target for target, _, _ in caller.calls] == ["bookkeeper", "archive"]


async def test_past_the_hand_overs_of_the_day_it_is_refused(
    handing_world: Wired,
) -> None:
    for number in (2, 3):
        handing_world.service.add(wire_message(f"m{number}", keywords=[SIGN]))
    caller = Caller()
    run = executor(handing_world, caller)
    for number in (1, 2, 3):
        ref = MessageRef(account_id=REF.account_id, message_id=f"m{number}")
        request = ActionRequest(
            Action.HAND_OVER, ref, target="archive", matched=(SIGN,)
        )
        [outcome] = await run([request])
    assert outcome is Outcome.REFUSED
    assert len(caller.calls) == 2


async def test_a_refusal_is_kept_and_not_asked_again(handing_world: Wired) -> None:
    caller = Caller(answer=Handed(accepted=False, refused="rejected"))
    run = executor(handing_world, caller)

    assert await run([hand(), MARK]) == [Outcome.REFUSED]
    assert await run([hand(), MARK]) == [Outcome.SKIPPED]
    [row] = [r for r in handing_world.store.actions(REF) if r.action == "hand_over"]
    assert (row.executed, row.ended) == (False, "refused")
    assert len(caller.calls) == 1 and not marked(handing_world)


async def test_no_answer_is_asked_again_under_the_same_id(handing_world: Wired) -> None:
    caller = Caller(away=1)
    run = executor(handing_world, caller)

    with pytest.raises(GatewayUnavailableError):
        await run([hand(), MARK])
    assert not marked(handing_world)
    assert await run([hand(), MARK]) == [Outcome.DONE, Outcome.DONE]

    first, second = caller.calls
    assert first[1] == second[1]
    ends = [
        r.ended for r in handing_world.store.actions(REF) if r.action == "hand_over"
    ]
    assert ends == ["unanswered", None]


async def test_the_last_attempt_without_an_answer_ends_unknown(
    handing_world: Wired,
) -> None:
    caller = Caller(away=5)
    run = executor(handing_world, caller)
    for _ in range(2):
        with pytest.raises(GatewayUnavailableError):
            await run([hand(), MARK])

    assert await run([hand(), MARK]) == [Outcome.SKIPPED]
    assert await run([hand(), MARK]) == [Outcome.SKIPPED]
    ends = [
        r.ended for r in handing_world.store.actions(REF) if r.action == "hand_over"
    ]
    assert ends == ["unanswered", "unanswered", "unknown"]
    assert len(caller.calls) == 3 and not marked(handing_world)


async def test_a_call_cut_off_counts_as_one_without_an_answer(
    handing_world: Wired,
) -> None:
    handing_world.store.add_action(
        REF,
        action="hand_over",
        argument="bookkeeper",
        before={"results": []},
        stage="full",
        executed=False,
        now=handing_world.clock(),
    )
    caller = Caller()

    assert await executor(handing_world, caller)([hand()]) == [Outcome.DONE]
    ends = [
        r.ended for r in handing_world.store.actions(REF) if r.action == "hand_over"
    ]
    assert ends == ["unanswered", None]
