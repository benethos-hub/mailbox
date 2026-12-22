"""A classification for a peer: the agent's decision on one message, read
and never acted on, nothing of the mail in what the peer is told."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.filing.agent import Filing
from benethos_mailbox_agents.agents.inquiries.agent import Inquiries
from benethos_mailbox_agents.contract import Agent, Context, Limits
from benethos_mailbox_agents.errors import ContractError
from benethos_mailbox_agents.records import (
    Classified,
    Decision,
    MailMessage,
    MessageRef,
    NotClassified,
    StepResult,
)
from benethos_mailbox_agents.runtime.classify import PeerClassifier, _ReadItems, told
from benethos_mailbox_agents.runtime.items import StoredItems
from benethos_mailbox_agents.runtime.model import InFlight

from ..agents_fake import ACCOUNT, wire_message
from ..agents_helpers import Echo, Wired, settings, wired

QUOTE = "the invoice for November"
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)


def ref(message_id: str) -> MessageRef:
    return MessageRef(account_id=ACCOUNT, message_id=message_id)


def classifier(world: Wired, agent: Echo | None = None) -> PeerClassifier:
    return PeerClassifier(
        agent or Echo(settings()),
        reader=world.mailbox,
        gateway=world.gateway,
        store=world.store,
        now=world.clock,
    )


async def test_a_message_is_classified_and_nothing_is_written_but_the_call(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text=f"Here is {QUOTE}."))
        world.fake_gateway.answer({"label": "match", "quote": QUOTE})
        caplog.set_level("INFO")

        found = await classifier(world).classify(ref("m1"))

        assert found == Classified(
            agent="echo",
            version="p1",
            label="match",
            source="model",
            found={"label": True},
        )
        assert QUOTE not in json.dumps(found.model_dump(mode="json"))
        assert world.store.model_calls_since(LONG_AGO) == 1
        # The call, which the limits of the day count, and no decision.
        assert [s.step for s in world.store.steps(ref("m1"))] == ["model"]
        assert world.store.actions(ref("m1")) == []
        assert world.service.writes() == []
        lines = [r.getMessage() for r in caplog.records]
        assert any("told a peer of message m1: classified" in x for x in lines)
        assert not any(QUOTE in x for x in lines)


async def test_a_label_without_its_quote_is_told_refused(tmp_path: Path) -> None:
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text="Nothing here."))
        world.fake_gateway.answer({"label": "match", "quote": QUOTE})

        found = await classifier(world).classify(ref("m1"))

    assert isinstance(found, Classified)
    assert found.refused is not None
    assert found.found == {"label": False}


async def test_a_decision_the_worker_stored_is_taken_without_a_call(
    tmp_path: Path,
) -> None:
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text="Text."))
        stored = Decision(label="other", source="model")
        world.store.add_step(
            ref("m1"),
            StepResult(
                step="decision",
                prompt_version="p1",
                result=stored.model_dump(mode="json"),
                duration_ms=1,
                at=world.clock(),
            ),
            "alias",
        )

        found = await classifier(world).classify(ref("m1"))

        assert isinstance(found, Classified) and found.label == "other"
        assert world.fake_gateway.requests == []


async def test_an_actor_answers_by_its_rules_without_a_decision_stored(
    tmp_path: Path,
) -> None:
    """An actor asks no model: a message its worker has not decided is
    decided by its rules, not refused for a limit of model calls."""
    rules = tmp_path / "filing.json"
    rules.write_text(
        json.dumps({"rules": [{"keywords": ["agent-invoice"], "move": "Invoices"}]}),
        encoding="utf-8",
    )
    actor = Filing(settings(filing_file=rules))
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", keywords=["agent-invoice"]))
        world.service.add(wire_message("m2"))
        asked = PeerClassifier(
            actor,
            reader=world.mailbox,
            gateway=world.gateway,
            store=world.store,
            now=world.clock,
        )

        first = await asked.classify(ref("m1"))
        second = await asked.classify(ref("m2"))

        assert isinstance(first, Classified) and first.label == "rule-1"
        assert first.source == "baseline"
        assert isinstance(second, Classified) and second.label == "none"
        assert world.store.model_calls_since(LONG_AGO) == 0
        assert world.service.writes() == []


async def test_a_message_gone_is_told_so(tmp_path: Path) -> None:
    async with wired(tmp_path) as world:
        found = await classifier(world).classify(ref("missing"))

    assert found == NotClassified(agent="echo", reason="message_gone")


async def test_the_limits_of_the_day_hold_for_a_peer(tmp_path: Path) -> None:
    class Spare(Echo):
        limits = Limits(model_calls_per_message=1, model_calls_per_day=0)

    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text=f"Here is {QUOTE}."))

        found = await classifier(world, Spare(settings())).classify(ref("m1"))

        assert found == NotClassified(agent="echo", reason="limit_reached")
        assert world.fake_gateway.requests == []


async def test_the_calls_under_way_of_the_worker_count_for_a_peer(
    tmp_path: Path,
) -> None:
    class Single(Echo):
        limits = Limits(model_calls_per_message=1, model_calls_per_day=1)

    worker_calls = InFlight()
    worker_calls.count = 1
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text=f"Here is {QUOTE}."))
        peer = PeerClassifier(
            Single(settings()),
            reader=world.mailbox,
            gateway=world.gateway,
            store=world.store,
            now=world.clock,
            in_flight=worker_calls,
        )

        found = await peer.classify(ref("m1"))

        assert found == NotClassified(agent="echo", reason="limit_reached")
        assert world.fake_gateway.requests == []


async def test_an_account_outside_the_settings_is_refused_unread(
    tmp_path: Path,
) -> None:
    other = MessageRef(account_id="acc2", message_id="m1")
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", account_id="acc2", text=f"{QUOTE}."))
        agent = Echo(settings(accounts=[ACCOUNT]))

        found = await classifier(world, agent).classify(other)

        assert found == NotClassified(agent="echo", reason="message_refused")
        assert not any("/messages/" in r.url.path for r in world.service.requests)
        assert world.fake_gateway.requests == []


async def test_a_message_the_agent_would_not_take_is_refused(tmp_path: Path) -> None:
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", folder_ids=["drafts"], text=f"{QUOTE}."))
        world.fake_gateway.answer({"label": "match", "quote": QUOTE})

        found = await classifier(world).classify(ref("m1"))

        assert found == NotClassified(agent="echo", reason="message_refused")
        assert world.fake_gateway.requests == []


RATE = "95 EUR per hour"


async def test_a_value_taken_from_the_mail_is_not_told(tmp_path: Path) -> None:
    agent = Inquiries(settings())
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text=f"Rate {RATE}."))
        stored = Decision(label="inquiry", source="model", fields={"rate": RATE})
        world.store.add_step(
            ref("m1"),
            StepResult(
                step="decision",
                prompt_version=agent.prompt_version,
                result=stored.model_dump(mode="json"),
                duration_ms=1,
                at=world.clock(),
            ),
            "alias",
        )

        found = await classifier(world, agent).classify(ref("m1"))

    assert isinstance(found, Classified) and found.label == "inquiry"
    assert found.fields == {}
    assert "rate" not in found.found
    assert RATE not in json.dumps(found.model_dump(mode="json"))


@pytest.mark.parametrize("agent", [Echo, Categorization, Inquiries])
def test_the_fields_are_told_only_with_the_setting(
    tmp_path: Path, agent: type[Agent]
) -> None:
    """Off tells the label alone, for every agent. On tells every field
    with whether its quote was found, a category of a list as a value
    taken from the mail."""
    listed = tmp_path / "categorization.json"
    group = {"name": "Telco", "keyword": "agent-telco", "senders": ["*@t.example"]}
    listed.write_text(json.dumps({"groups": [group]}), encoding="utf-8")
    decision = Decision(label="Telco", source="model", fields={"kind": "Invoice"})

    off = told(agent(settings(categorization_file=listed)), decision)
    on = told(agent(settings(categorization_file=listed, a2a_fields=True)), decision)

    assert off.fields == {} and off.found == {"label": True}
    assert on.fields == {"kind": "Invoice"}
    assert on.found == {"label": True, "kind": True}


async def test_a_message_asked_again_counts_against_its_limit(tmp_path: Path) -> None:
    class Single(Echo):
        limits = Limits(model_calls_per_message=1, model_calls_per_day=5)

    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text=f"Here is {QUOTE}."))
        world.fake_gateway.answer({"label": "match", "quote": QUOTE})
        world.fake_gateway.answer({"label": "match", "quote": QUOTE})
        asked = classifier(world, Single(settings()))

        first = await asked.classify(ref("m1"))
        second = await asked.classify(ref("m1"))

        assert isinstance(first, Classified)
        assert second == NotClassified(agent="echo", reason="limit_reached")
        assert len(world.fake_gateway.requests) == 1


async def test_a_classification_opens_closes_and_restarts_no_item(
    tmp_path: Path,
) -> None:
    async with wired(tmp_path) as world:
        items = _ReadItems(StoredItems(world.store, world.clock))
        with pytest.raises(ContractError):
            await items.open(ref("m1"), None, world.clock())
        with pytest.raises(ContractError):
            await items.restart(ref("m1"), world.clock())
        with pytest.raises(ContractError):
            await items.close(ref("m1"), "done")
        assert await items.get(ref("m1")) is None
        assert await items.due(world.clock()) == []


async def test_a_stored_decision_of_another_shape_is_decided_anew(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi", text=f"Here is {QUOTE}."))
        world.fake_gateway.answer({"label": "match", "quote": QUOTE})
        world.store.add_step(
            ref("m1"),
            StepResult(
                step="decision",
                prompt_version="p1",
                model=world.gateway.model,
                result={"gone_field": QUOTE},
                at=world.clock(),
            ),
            world.gateway.model,
        )

        found = await classifier(world).classify(ref("m1"))

        assert isinstance(found, Classified) and found.label == "match"
        assert QUOTE not in caplog.text


async def test_any_other_error_tells_the_peer_a_reason_alone(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A key the gateway refuses, and an error nobody expects: its text
    stays out of the answer and of the log."""

    class Fails(Echo):
        async def decide(self, message: MailMessage, context: Context) -> Decision:
            raise RuntimeError(QUOTE)

    async with wired(tmp_path) as world:
        world.service.add(wire_message("m1", subject="Hi"))
        world.fake_gateway.answer(httpx.Response(401, json={"error": QUOTE}))

        for agent, named in (
            (None, "ConfigError(config)"),
            (Fails(settings()), "RuntimeError"),
        ):
            caplog.clear()
            found = await classifier(world, agent).classify(ref("m1"))

            assert found == NotClassified(agent="echo", reason="unavailable")
            lines = [r.getMessage() for r in caplog.records]
            assert f"echo failed step classify of message m1: {named}" in lines
            assert QUOTE not in caplog.text
