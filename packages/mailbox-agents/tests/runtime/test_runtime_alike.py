"""Earlier decisions alike in the runtime: one embedding per attempt, its
step without a vector, the examples a checked decision of the model
leaves, and their end."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from benethos_mailbox_agents.contract import (
    Context,
    Exemplar,
    Exemplars,
    Limits,
    Neighbour,
)
from benethos_mailbox_agents.errors import GatewayUnavailableError
from benethos_mailbox_agents.llm.gateway import Gateway
from benethos_mailbox_agents.records import Decision, MailMessage
from benethos_mailbox_agents.runtime.alike import ExampleIndex, shortened
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.sources.mailbox import connect
from benethos_mailbox_agents.store import Example, Store

from ..agents_fake import FakeGateway, FakeService, wire_message
from ..agents_helpers import Echo, Wired, render, settings
from ..clocks import Clock
from .loop_helpers import MATCH, ref, state_of

SPACE = "topic"
OTHER = "kind"
# The vector of a text by what it says.
VECTORS = {"invoice": [1.0, 0.1, 0.0], "lunch": [0.0, 1.0, 0.2]}


class Embeddings(FakeGateway):
    """The fake gateway, with the embeddings API: a vector by a word of
    the text, or ``status`` while it is set. With ``pause`` set, each
    embedding is answered after it, so several may be under way at once."""

    def __init__(self) -> None:
        super().__init__()
        self.embedded: list[str] = []
        self.status: int | None = None
        self.pause = 0.0

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle_late)

    async def handle_late(self, request: httpx.Request) -> httpx.Response:
        if self.pause and request.url.path.endswith("/embeddings"):
            await asyncio.sleep(self.pause)
        return self.handle(request)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/embeddings"):
            return super().handle(request)
        self.requests.append(request)
        text = json.loads(request.content)["input"]
        self.embedded.append(text)
        if self.status is not None:
            return httpx.Response(self.status, json={"error": {"message": "no"}})
        word = next((w for w in VECTORS if w in text.lower()), "lunch")
        return httpx.Response(
            200,
            json={
                "data": [{"embedding": VECTORS[word]}],
                "model": "embedder-4b",
                "usage": {"prompt_tokens": 9},
            },
        )


class _Labels(Exemplars):
    """The label of a decision, in the space it was asked for."""

    def of(self, decision: Decision) -> list[Exemplar]:
        return [Exemplar(SPACE, decision.label)]


class Remembering(Echo):
    """Echo that asks for earlier decisions alike before the model, in
    two spaces with the same text, and keeps its label."""

    exemplars = _Labels()
    limits = Limits(
        model_calls_per_message=1, model_calls_per_day=100, embeddings_per_day=100
    )
    found: dict[str, list[Neighbour]] = {}

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        text = render(message)
        for space in (SPACE, OTHER):
            near = await context.alike.neighbours(
                space, text, least=0.5, thread_id=message.thread_id
            )
            if space == SPACE:
                Remembering.found[message.ref.message_id] = near
        return await super().decide(message, context)


class FewEmbeddings(Remembering):
    limits = Limits(
        model_calls_per_message=1, model_calls_per_day=100, embeddings_per_day=1
    )


@asynccontextmanager
async def _wired(tmp_path: Path) -> AsyncIterator[Wired]:
    service, gateway = FakeService(), Embeddings()
    async with (
        connect(
            "https://mailbox.example.test",
            "service-token",
            transport=service.transport(),
        ) as mailbox,
        Gateway(
            "https://gateway.example.test/v1",
            "gateway-key",
            "alias",
            timeout=120.0,
            transport=gateway.transport(),
        ) as opened,
    ):
        with Store.open(tmp_path / "echo.db") as store:
            yield Wired(service, gateway, mailbox, opened, store, Clock())


@pytest.fixture
async def alike_world(tmp_path: Path) -> AsyncIterator[Wired]:
    Remembering.found = {}
    async with _wired(tmp_path) as found:
        yield found


def _fake(world: Wired) -> Embeddings:
    assert isinstance(world.fake_gateway, Embeddings)
    return world.fake_gateway


def _worker(world: Wired, agent: type[Echo] = Remembering, **values: Any) -> Worker:
    chosen = {"embedding_model": "embedder", **values}
    return Worker(
        agent=agent(settings(stage="full", **chosen)),
        store=world.store,
        mailbox=world.mailbox,
        gateway=world.gateway,
        now=world.clock,
        embedder=world.gateway,
    )


def _queue(world: Wired, message_id: str, subject: str, **more: Any) -> None:
    world.service.add(wire_message(message_id, subject=subject, **more), change=None)
    world.store.enqueue(ref(message_id), world.clock())
    world.clock.advance(seconds=1)


def _steps(world: Wired, message_id: str, step: str) -> list[Any]:
    return [s for s in world.store.steps(ref(message_id)) if s.step == step]


async def test_a_mail_alike_an_earlier_one_finds_its_decision(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    _queue(alike_world, "m2", "Your invoice 2")
    alike_world.fake_gateway.answer(MATCH, MATCH)

    await _worker(alike_world).process_due()

    assert Remembering.found["m1"] == []
    [near] = Remembering.found["m2"]
    assert (near.message_id, near.value) == ("m1", "match")
    assert near.similarity == pytest.approx(1.0)
    assert alike_world.store.count_examples(SPACE) == 2


async def test_one_embedding_per_attempt_however_often_the_agent_asks(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)

    await _worker(alike_world).process_due()

    assert len(_fake(alike_world).embedded) == 1
    assert len(_steps(alike_world, "m1", "embedding")) == 1


async def test_the_step_of_an_embedding_holds_no_vector_and_no_text(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)

    await _worker(alike_world).process_due()

    [step] = _steps(alike_world, "m1", "embedding")
    assert step.result == {"dimensions": 3}
    assert (step.model, step.tokens_in) == ("embedder-4b", 9)
    assert "invoice" not in json.dumps(step.model_dump(mode="json")).lower()


async def test_the_daily_limit_of_embeddings_leaves_the_mail_to_the_model(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    _queue(alike_world, "m2", "Your invoice 2")
    alike_world.fake_gateway.answer(MATCH, MATCH)

    await _worker(alike_world, FewEmbeddings).process_due()

    assert len(_fake(alike_world).embedded) == 1
    assert Remembering.found["m2"] == []
    assert (state_of(alike_world, "m1"), state_of(alike_world, "m2")) == (
        "done",
        "done",
    )
    assert alike_world.store.count_examples() == 1


class FewAtOnce(FewEmbeddings):
    decides_alone = True


async def test_the_daily_limit_of_embeddings_holds_with_several_at_once(
    alike_world: Wired,
) -> None:
    for n in range(1, 5):
        _queue(alike_world, f"m{n}", f"Your invoice {n}")
    alike_world.fake_gateway.answer(*[MATCH] * 4)
    _fake(alike_world).pause = 0.01

    await _worker(alike_world, FewAtOnce, model_calls_at_once=4).process_due()

    assert len(_fake(alike_world).embedded) == 1
    assert alike_world.store.count_examples() == 1


async def test_a_mail_of_the_same_thread_is_no_neighbour(alike_world: Wired) -> None:
    _queue(alike_world, "m1", "Your invoice 1", thread_id="t1")
    _queue(alike_world, "m2", "Re: Your invoice 1", thread_id="t1")
    alike_world.fake_gateway.answer(MATCH, MATCH)

    await _worker(alike_world).process_due()

    assert Remembering.found["m2"] == []


async def test_the_examples_of_another_model_are_not_searched(
    alike_world: Wired,
) -> None:
    alike_world.store.add_example(
        Example(
            ref=ref("old"),
            thread_id=None,
            space=SPACE,
            model="embedder-8b/3",
            value="match",
            vector=shortened((1.0, 0.1, 0.0)),
            at=alike_world.clock(),
        )
    )
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)

    await _worker(alike_world).process_due()

    assert Remembering.found["m1"] == []


async def test_a_refused_decision_keeps_no_example(alike_world: Wired) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer({"label": "match", "quote": "not in the mail"})

    await _worker(alike_world).process_due()

    assert state_of(alike_world, "m1") == "decided"
    assert alike_world.store.count_examples() == 0


class ByRule(Remembering):
    """Asks for neighbours, then decides by its rule alone."""

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        await context.alike.neighbours(
            SPACE, render(message), least=0.5, thread_id=None
        )
        return self.baseline(message)


async def test_a_decision_by_rule_keeps_no_example(alike_world: Wired) -> None:
    _queue(alike_world, "m1", "Your invoice 1")

    await _worker(alike_world, ByRule).process_due()

    assert state_of(alike_world, "m1") == "done"
    assert len(_fake(alike_world).embedded) == 1
    assert alike_world.store.count_examples() == 0


async def test_a_message_found_gone_loses_its_examples(alike_world: Wired) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)
    run = _worker(alike_world)
    await run.process_due()
    assert alike_world.store.count_examples() == 1
    del alike_world.service.messages[("acc1", "m1")]
    alike_world.store.enqueue(ref("m1"), alike_world.clock(), again=True)

    await run.process_due()

    assert state_of(alike_world, "m1") == "skipped"
    assert alike_world.store.count_examples() == 0


async def test_a_message_found_gone_while_observed_loses_its_examples(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)
    run = _worker(alike_world)
    await run.process_due()
    assert alike_world.store.count_examples() == 1
    del alike_world.service.messages[("acc1", "m1")]

    await run.feed.observe(ref("m1"))

    assert alike_world.store.count_examples() == 0


async def test_old_examples_go_and_a_space_keeps_its_newest(
    alike_world: Wired,
) -> None:
    for n in range(4):
        _queue(alike_world, f"m{n}", f"Your invoice {n}")
    alike_world.fake_gateway.answer(*[MATCH] * 4)
    run = _worker(alike_world, alike_examples=2, alike_retention_days=1)
    await run.process_due()
    assert alike_world.store.count_examples(SPACE) == 4

    run.runner.examples.purge(alike_world.clock())
    assert alike_world.store.count_examples(SPACE) == 2
    run.runner.examples.purge(alike_world.clock() + timedelta(days=2))
    assert alike_world.store.count_examples(SPACE) == 0


def test_a_purge_cuts_the_examples_in_memory_without_reading_them_again(
    alike_world: Wired, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = alike_world.store
    now = alike_world.clock()
    for n, days in enumerate((5, 0, 0, 0)):
        store.add_example(
            Example(
                ref=ref(f"m{n}"),
                thread_id=None,
                space=SPACE,
                model="embedder-4b/3",
                value="label",
                vector=(1.0, 0.0, 0.0),
                at=now - timedelta(days=days) + timedelta(minutes=n),
            )
        )
    index = ExampleIndex(store)
    assert len(index.of(SPACE, "embedder-4b/3")) == 4

    def read_again(space: str, model: str) -> list[Example]:
        raise AssertionError("the examples were read again")

    monkeypatch.setattr(store, "examples", read_again)
    index.purge(now, settings(alike_examples=2, alike_retention_days=1))

    assert [k.ref for k in index.of(SPACE, "embedder-4b/3")] == [ref("m2"), ref("m3")]


async def test_an_agent_that_never_asks_embeds_nothing_and_keeps_nothing(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)

    await _worker(alike_world, Echo).process_due()

    assert state_of(alike_world, "m1") == "done"
    assert _fake(alike_world).embedded == []
    assert alike_world.store.count_examples() == 0
    assert _steps(alike_world, "m1", "embedding") == []


async def test_without_an_embedding_model_nothing_is_embedded(
    alike_world: Wired,
) -> None:
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)

    await _worker(alike_world, embedding_model=None).process_due()

    assert state_of(alike_world, "m1") == "done"
    assert _fake(alike_world).embedded == []
    assert alike_world.store.count_examples() == 0


async def test_a_refused_embedding_leaves_the_mail_to_the_model(
    alike_world: Wired,
) -> None:
    _fake(alike_world).status = 400
    _queue(alike_world, "m1", "Your invoice 1")
    alike_world.fake_gateway.answer(MATCH)

    await _worker(alike_world).process_due()

    row = alike_world.store.message(ref("m1"))
    assert row is not None
    assert (row.state, row.attempts) == ("done", 0)
    assert alike_world.store.count_examples() == 0
    assert _steps(alike_world, "m1", "embedding") == []


async def test_an_embedding_service_away_is_a_gateway_away(
    alike_world: Wired,
) -> None:
    _fake(alike_world).status = 503
    _queue(alike_world, "m1", "Your invoice 1")

    with pytest.raises(GatewayUnavailableError):
        await _worker(alike_world).drain()

    row = alike_world.store.message(ref("m1"))
    assert row is not None
    assert (row.state, row.attempts) == ("pending", 0)
    assert alike_world.fake_gateway.answers == []
