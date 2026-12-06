"""The actor handover through the runtime, over the fake service and a
fake gateway: one message to the other agent by its keywords and its
sender check, its keyword after an accepted call, no model asked."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from benethos_mailbox_agents.agents.handover.agent import Handover
from benethos_mailbox_agents.contract import (
    Action,
    HandOverRule,
    Placed,
    Shown,
    ShownAction,
    discover,
)
from benethos_mailbox_agents.errors import BudgetSpentError
from benethos_mailbox_agents.llm.gateway import Handed
from benethos_mailbox_agents.records import Decision, MessageRef
from benethos_mailbox_agents.runtime import grants
from benethos_mailbox_agents.runtime.handovers import Handing
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.runtime.readiness import readiness
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.store import NO_INSTANCE, Result

from ...agents_fake import ACCOUNT, wire_message
from ...agents_helpers import Wired, actions, decision, held, settings, wired

INVOICE = "agent-invoice"


@dataclass
class Caller:
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def hand_over(
        self, target: str, message_id: str, parts: list[dict[str, Any]]
    ) -> Handed:
        self.calls.append({"target": target, **parts[0]["data"]})
        return Handed(accepted=True, made="their-1")


class Nothing:
    def result(self, label: str, ref: MessageRef) -> Result:
        return Result(label, missing=NO_INSTANCE)


def agent(tmp_path: Path, stage: str = "full", **rule: Any) -> Handover:
    path = tmp_path / "handover.json"
    found = {"keywords": [INVOICE], "to": "bookkeeper", **rule}
    path.write_text(json.dumps({"rules": [found]}), encoding="utf-8")
    return Handover(settings(stage=stage, handover_file=path))


async def run(world: Wired, found: Handover, caller: Caller) -> str:
    ref = MessageRef(account_id=ACCOUNT, message_id="m1")
    world.store.enqueue(ref, world.clock())
    handing = Handing(caller=caller, results=Nothing(), attempts=3)
    await Worker(
        agent=found,
        store=world.store,
        mailbox=world.mailbox,
        gateway=world.gateway,
        now=world.clock,
        handing=handing,
    ).process_due()
    row = world.store.message(ref)
    assert row is not None
    return row.state


def test_the_registry_finds_it() -> None:
    assert discover()["handover"] is Handover


async def test_in_full_it_hands_on_and_marks(tmp_path: Path) -> None:
    caller = Caller()
    async with wired(tmp_path) as world:
        world.service.add(
            wire_message("m1", keywords=[INVOICE], sender_check="pass"), change=None
        )

        found = agent(tmp_path, results=["summarizing"])
        assert await run(world, found, caller) == "done"

        assert caller.calls == [
            {
                "target": "bookkeeper",
                "account_id": ACCOUNT,
                "message_id": "m1",
                "keywords": [INVOICE],
                "results": [{"agent": "summarizing", "missing": NO_INSTANCE}],
            }
        ]
        assert world.service.messages[(ACCOUNT, "m1")]["keywords"] == [
            INVOICE,
            "agent-handed-over",
        ]
        assert world.fake_gateway.requests == []
        assert decision(world, "m1")["label"] == "rule-1"


async def test_in_suggest_it_records_only(tmp_path: Path) -> None:
    caller = Caller()
    async with wired(tmp_path) as world:
        world.service.add(
            wire_message("m1", keywords=[INVOICE], sender_check="pass"), change=None
        )

        assert await run(world, agent(tmp_path, "suggest"), caller) == "done"

        assert caller.calls == []
        assert actions(world, "m1") == [
            ("hand_over", "bookkeeper", False),
            ("add_keyword", "agent-handed-over", False),
        ]


async def test_a_sender_check_that_did_not_pass_records_only(tmp_path: Path) -> None:
    caller = Caller()
    async with wired(tmp_path) as world:
        world.service.add(
            wire_message("m1", keywords=[INVOICE], sender_check="unknown"),
            change=None,
        )

        await run(world, agent(tmp_path), caller)

        assert caller.calls == []
        assert actions(world, "m1") == [("hand_over", "bookkeeper", False)]
        assert held(world, "m1") == ["sender_check"]


async def test_with_the_check_off_an_unknown_sender_is_handed_on(
    tmp_path: Path,
) -> None:
    caller = Caller()
    async with wired(tmp_path) as world:
        world.service.add(
            wire_message("m1", keywords=[INVOICE], sender_check="unknown"),
            change=None,
        )

        await run(world, agent(tmp_path, sender_check="off"), caller)

        assert len(caller.calls) == 1


async def test_a_failed_sender_check_is_never_handed_on(tmp_path: Path) -> None:
    caller = Caller()
    async with wired(tmp_path) as world:
        world.service.add(
            wire_message("m1", keywords=[INVOICE], sender_check="fail"), change=None
        )

        await run(world, agent(tmp_path, sender_check="off"), caller)

        assert caller.calls == []


async def test_a_message_it_marked_is_not_taken(tmp_path: Path) -> None:
    caller = Caller()
    async with wired(tmp_path) as world:
        world.service.add(
            wire_message(
                "m1", keywords=[INVOICE, "agent-handed-over"], sender_check="pass"
            ),
            change=None,
        )

        assert await run(world, agent(tmp_path), caller) == "skipped"
        assert caller.calls == []


@dataclass
class Spent(Caller):
    async def hand_over(
        self, target: str, message_id: str, parts: list[dict[str, Any]]
    ) -> Handed:
        self.calls.append({"target": target, **parts[0]["data"]})
        raise BudgetSpentError("the budget of the gateway key is spent")


async def test_a_gateway_out_of_budget_is_asked_once_in_a_pass(
    tmp_path: Path,
) -> None:
    """The second message makes no link and no call: it waits, as the
    first does, with no attempt counted."""
    caller = Spent()
    found = agent(tmp_path, include=["attachments"])
    async with wired(tmp_path) as world:
        for named in ("m1", "m2"):
            world.service.add(
                wire_message(
                    named,
                    keywords=[INVOICE],
                    sender_check="pass",
                    attachments=[
                        {"filename": "a.pdf", "content_type": "application/pdf"}
                    ],
                ),
                change=None,
            )
            world.store.enqueue(
                MessageRef(account_id=ACCOUNT, message_id=named), world.clock()
            )
        await Worker(
            agent=found,
            store=world.store,
            mailbox=world.mailbox,
            gateway=world.gateway,
            now=world.clock,
            handing=Handing(caller=caller, results=Nothing(), attempts=3),
        ).process_due()

        assert len(caller.calls) == 1
        assert len(world.service.shared) == 1
        for named in ("m1", "m2"):
            row = world.store.message(MessageRef(account_id=ACCOUNT, message_id=named))
            assert row is not None
            assert (row.state, row.attempts) == ("pending", 0)
            assert actions(world, named) == []


def test_it_names_its_targets_and_results(tmp_path: Path) -> None:
    found = agent(tmp_path, results=["summarizing", "categorization/books"])
    found.prepare()

    assert found.hands_over() == (
        HandOverRule((INVOICE,), "bookkeeper", ("summarizing", "categorization/books")),
    )
    assert found.waiting() == (INVOICE,)
    assert found.keywords() == {"agent-handed-over"}
    assert found.prompt_version.startswith("v1-list-")


def test_it_names_what_of_the_mail_goes_along(tmp_path: Path) -> None:
    found = agent(tmp_path, include=["text"])
    found.prepare()

    [rule] = found.hands_over()
    assert rule.include == ("text",)
    placed = Placed(
        ref=MessageRef(account_id=ACCOUNT, message_id="m1"),
        folders=(),
        keywords=(INVOICE,),
        sender_check="pass",
    )
    [hand, _] = found.act(found.rule(placed), placed)
    assert hand.include == ("text",)


def test_it_needs_the_gateway_but_no_model(tmp_path: Path) -> None:
    path = tmp_path / "handover.json"
    path.write_text(json.dumps({"rules": [{"keywords": [INVOICE], "to": "b"}]}))
    found = readiness(
        Handover,
        Settings(
            service_url="https://mailbox.example.test",
            service_token="t",
            handover_file=path,
        ),
    )

    assert found.missing == (
        "MAILBOX_AGENTS_GATEWAY_URL",
        "MAILBOX_AGENTS_GATEWAY_KEY",
    )


def test_the_report_counts_per_rule(tmp_path: Path) -> None:
    found = agent(tmp_path)
    rule = Decision(label="rule-1", source="baseline")

    def shown(*done: bool) -> Shown:
        taken = [ShownAction(Action.HAND_OVER, d, "bookkeeper") for d in done]
        return Shown(sender="", decision=rule, actions=taken)

    lines = found.summarize([shown(True), shown(False), shown()])

    assert lines == ["rules:", "  rule-1: 1 handed, 1 recorded, 1 left"]


async def test_status_names_an_account_that_checks_no_sender(tmp_path: Path) -> None:
    async with wired(tmp_path) as world:
        world.service.me_accounts[ACCOUNT] = {"capabilities": ["keywords"]}

        assert await grants.lines(agent(tmp_path), world.mailbox) == [
            "sender check in acc1: none, what waits for a passed check is recorded "
            "only: set its authserv_id in the mailbox service"
        ]
        assert not agent(tmp_path, sender_check="off").checks_senders()
