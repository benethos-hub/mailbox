"""The executor and a message handed to another agent: only in ``full``,
only to a target and with results the agent names, for keywords the
message carries, once per message and target, at most the hand-overs of
the day, the message built by the runtime with what of the mail a rule
names, and a call without an answer asked again under the same id until
it ends ``unknown``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.contract import (
    Action,
    ActionRequest,
)
from benethos_mailbox_agents.errors import (
    BudgetSpentError,
    ConfigError,
    GatewayUnavailableError,
    MailboxUnavailableError,
)
from benethos_mailbox_agents.llm.gateway import Handed
from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.runtime import handovers
from benethos_mailbox_agents.runtime.actions import Executor, Outcome
from benethos_mailbox_agents.store import (
    NOT_DECIDED,
    NOT_READABLE,
    Files,
    Results,
    Store,
)

from ..agents_fake import wire_message
from ..agents_helpers import Wired, profile, settings
from .actions_helpers import REF
from .handovers_helpers import (
    MARK,
    SIGN,
    TOLD,
    Caller,
    Hander,
    Roomy,
    executor,
    hand,
    marked,
)


async def test_full_hands_on_and_marks(handing_world: Wired) -> None:
    caller = Caller()
    run = executor(handing_world, caller)

    assert await run([hand(results=("summarizing", "categorization/books")), MARK]) == [
        Outcome.DONE,
        Outcome.DONE,
    ]

    [(target, key, parts)] = caller.calls
    assert target == "bookkeeper"
    assert key == handovers.message_id(run.agent, REF, "bookkeeper")
    [part] = parts
    assert part["data"] == {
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
        hand(include=("text",)),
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


async def test_the_hand_overs_of_the_day_count_the_refused_calls(
    handing_world: Wired,
) -> None:
    for number in (2, 3):
        handing_world.service.add(wire_message(f"m{number}", keywords=[SIGN]))
    caller = Caller(answer=Handed(accepted=False, refused="status_400"))
    run = executor(handing_world, caller)
    found = []
    for number in (1, 2, 3):
        ref = MessageRef(account_id=REF.account_id, message_id=f"m{number}")
        request = ActionRequest(
            Action.HAND_OVER, ref, target="archive", matched=(SIGN,)
        )
        found.extend(await run([request]))

    assert found == [Outcome.REFUSED] * 3
    assert len(caller.calls) == 2


async def test_the_hand_overs_of_the_day_count_each_attempt(
    handing_world: Wired,
) -> None:
    caller = Caller(away=5)
    run = executor(handing_world, caller)
    for _ in range(2):
        with pytest.raises(GatewayUnavailableError):
            await run([hand(), MARK])

    assert await run([hand(), MARK]) == [Outcome.REFUSED]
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


async def test_a_spent_budget_counts_no_attempt(handing_world: Wired) -> None:
    """More refusals of a spent budget than attempts allowed: the message
    waits with no row of the hand-over, and goes once the budget is back."""
    caller = Caller(spent=5)
    run = executor(handing_world, caller)
    for _ in range(5):
        with pytest.raises(BudgetSpentError):
            await run([hand(), MARK])
        assert [
            r for r in handing_world.store.actions(REF) if r.action == "hand_over"
        ] == []

    assert await run([hand(), MARK]) == [Outcome.DONE, Outcome.DONE]
    assert len({call[1] for call in caller.calls}) == 1
    assert marked(handing_world)


async def test_a_fault_of_the_setup_drops_the_call_and_refuses_nothing(
    handing_world: Wired,
) -> None:
    """A key the gateway does not take ends the agent: the recorded call
    is dropped, so the message is handed on once the key is corrected."""

    class Wrong(Caller):
        async def hand_over(
            self, target: str, message_id: str, parts: list[dict[str, Any]]
        ) -> Handed:
            raise ConfigError("the gateway refused the key (401)")

    with pytest.raises(ConfigError):
        await executor(handing_world, Wrong())([hand(), MARK])

    assert handing_world.store.actions(REF) == []
    assert not marked(handing_world)
    assert await executor(handing_world, Caller())([hand(), MARK]) == [
        Outcome.DONE,
        Outcome.DONE,
    ]


async def test_the_last_attempt_without_an_answer_ends_unknown(
    handing_world: Wired,
) -> None:
    caller = Caller(away=5)
    run = executor(handing_world, caller, agent=Roomy)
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


async def test_a_call_cut_off_ends_the_row_of_its_own_target_alone(
    handing_world: Wired,
) -> None:
    for target in ("bookkeeper", "archive"):
        handing_world.store.add_action(
            REF,
            action="hand_over",
            argument=target,
            before={"results": []},
            stage="full",
            executed=False,
            now=handing_world.clock(),
        )

    await executor(handing_world, Caller())([hand()])

    ends = [
        (r.argument, r.ended, r.executed)
        for r in handing_world.store.actions(REF)
        if r.action == "hand_over"
    ]
    assert ends == [
        ("bookkeeper", "unanswered", False),
        ("archive", None, False),
        ("bookkeeper", None, True),
    ]


async def test_the_text_that_goes_along_is_cut(handing_world: Wired) -> None:
    """Every length of it is one a stranger chooses."""
    handing_world.service.add(
        wire_message(
            "m1",
            keywords=[SIGN],
            sender="a" * 1000 + "@example.test",
            sender_name="n" * 1000,
            subject="s" * 1000,
            text="t" * 100_000,
        )
    )
    caller = Caller()

    await executor(handing_world, caller)(
        [hand(target="reader", results=(), include=("text",))]
    )

    [(_, _, [_, text])] = caller.calls
    assert text["text"] == (
        f"{handovers.MAIL_NOTE}\n"
        f"From: {'n' * 300} <{'a' * 320}>\nSubject: {'s' * 300}\n\n{'t' * 8000}"
    )


def with_files(handing_world: Wired) -> None:
    """The message with a file and an inline image."""
    files = [
        {"filename": "offer.pdf", "content_type": "application/pdf"},
        {"filename": "logo.png", "content_type": "image/png", "inline": True},
    ]
    handing_world.service.add(
        wire_message(
            "m1", keywords=["$seen", SIGN], sender_name="Some One", attachments=files
        )
    )


async def test_the_text_and_the_files_go_along_where_a_rule_names_them(
    handing_world: Wired,
) -> None:
    with_files(handing_world)
    caller = Caller()
    run = executor(handing_world, caller)

    reading = hand(target="reader", results=(), include=("text", "attachments"))
    assert await run([reading, MARK]) == [Outcome.DONE, Outcome.DONE]

    [(_, _, parts)] = caller.calls
    data, text, file = parts
    assert data["data"]["message_id"] == "m1"
    assert text == {
        "text": f"{handovers.MAIL_NOTE}\n"
        "From: Some One <someone@example.test>\nSubject: Hello\n\nHello.",
        "mediaType": "text/plain",
    }
    assert file == {
        "url": "https://mail.example.test/v1/shared/m1-att0",
        "mediaType": "application/pdf",
        "filename": "offer.pdf",
    }
    assert handing_world.service.shared == ["att0"]
    [row] = [r for r in handing_world.store.actions(REF) if r.action == "hand_over"]
    assert "shared" not in str(row.before) and row.made == "their-1"


async def test_no_link_is_made_where_no_rule_names_the_files(
    handing_world: Wired,
) -> None:
    with_files(handing_world)
    caller = Caller()

    reading = hand(target="reader", results=(), include=("text",))
    assert await executor(handing_world, caller)([reading]) == [Outcome.DONE]

    assert len(caller.calls[0][2]) == 2 and handing_world.service.shared == []


async def test_a_link_refused_ends_the_hand_over_refused(handing_world: Wired) -> None:
    with_files(handing_world)
    handing_world.service.write_refusal = (403, "forbidden")
    caller = Caller()

    files = hand(target="reader", results=(), include=("attachments",))
    assert await executor(handing_world, caller)([files, MARK]) == [Outcome.REFUSED]

    assert caller.calls == []
    [row] = [r for r in handing_world.store.actions(REF) if r.action == "hand_over"]
    assert (row.executed, row.ended) == (False, "refused")


async def test_a_service_away_while_linking_leaves_no_row(
    handing_world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_files(handing_world)

    async def away(ref: MessageRef, attachment_id: str) -> None:
        raise MailboxUnavailableError("away")

    monkeypatch.setattr(handing_world.mailbox, "share", away)
    caller = Caller()

    files = hand(target="reader", results=(), include=("attachments",))
    with pytest.raises(MailboxUnavailableError):
        await executor(handing_world, caller)([files, MARK])

    assert caller.calls == []
    assert [
        r for r in handing_world.store.actions(REF) if r.action == "hand_over"
    ] == []


async def test_a_result_stored_in_another_shape_goes_as_not_readable(
    handing_world: Wired, tmp_path: Path
) -> None:
    others = tmp_path / "others"
    others.mkdir()
    with Store.open(others / "summarizing.db") as store:
        store.add_step(
            REF,
            StepResult(
                step="decision",
                prompt_version="v9",
                result={"label": "asks", "source": "model", "mood": "calm"},
                at=handing_world.clock(),
            ),
            "alias",
        )
        store.set_profile(
            profile(handing_world.clock()).model_copy(
                update={"agent": "summarizing", "instance": None}
            )
        )
    caller = Caller()
    run = Executor(
        agent=Hander(settings(stage="full")),
        store=handing_world.store,
        mailbox=handing_world.mailbox,
        now=handing_world.clock,
        handing=handovers.Handing(
            caller=caller, results=Results([Files(others)]), attempts=3
        ),
    )

    assert await run([hand(), MARK]) == [Outcome.DONE, Outcome.DONE]

    [(_, _, [part])] = caller.calls
    assert part["data"]["results"] == [
        {"agent": "summarizing", "missing": NOT_READABLE}
    ]
