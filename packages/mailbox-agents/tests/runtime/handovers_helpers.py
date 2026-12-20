"""What the tests of hand-overs share: the agent that hands on, the
gateway as the other agent answers, the results of the other agents, the
executor and the requests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
    HandOverRule,
    Limits,
)
from benethos_mailbox_agents.errors import BudgetSpentError, GatewayUnavailableError
from benethos_mailbox_agents.llm.gateway import Handed
from benethos_mailbox_agents.records import Classified, MessageRef
from benethos_mailbox_agents.runtime import handovers
from benethos_mailbox_agents.runtime.actions import Executor
from benethos_mailbox_agents.store import NOT_DECIDED, Result

from ..agents_helpers import Wired, settings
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
            HandOverRule((SIGN,), "reader", (), ("text", "attachments")),
        )


@dataclass
class Caller:
    """The gateway as the other agent answers: accepts, refuses, or gives
    no answer for as many calls as ``away`` says."""

    answer: Handed = field(
        default_factory=lambda: Handed(accepted=True, made="their-1")
    )
    away: int = 0
    spent: int = 0
    calls: list[tuple[str, str, list[dict[str, Any]]]] = field(default_factory=list)

    async def hand_over(
        self, target: str, message_id: str, parts: list[dict[str, Any]]
    ) -> Handed:
        self.calls.append((target, message_id, parts))
        if self.spent:
            self.spent -= 1
            raise BudgetSpentError("the budget of the gateway key is spent")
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


class Roomy(Hander):
    """Hander, with room for more hand-overs than attempts."""

    limits: ClassVar[Limits] = Limits(hand_overs_per_day=10)


def executor(
    handing_world: Wired,
    caller: Caller,
    stage: str = "full",
    agent: type[Hander] = Hander,
) -> Executor:
    return Executor(
        agent=agent(settings(stage=stage)),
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
