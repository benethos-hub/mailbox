"""The examples embedded anew under another embedding model: their
categories kept, no chat call, and where a run stops."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from benethos_mailbox_agents.contract import Exemplars, Limits
from benethos_mailbox_agents.errors import (
    AnswerRefusedError,
    GatewayUnavailableError,
    MailboxRefusedError,
    MessageGoneError,
)
from benethos_mailbox_agents.llm.gateway import Embedding
from benethos_mailbox_agents.records import MailMessage, MessageRef, Thread
from benethos_mailbox_agents.runtime.alike import shortened
from benethos_mailbox_agents.runtime.rebuild import rebuild
from benethos_mailbox_agents.store import Example, Store

from ..agents_helpers import Echo, settings
from ..clocks import Clock

SPACE = "kind-1"
GONE_SPACE = "kind-0"
OLD = "embedder-4b/3"
NEW = "embedder-8b/3"
FIRST = datetime(2026, 11, 1, tzinfo=UTC)


class _Kinds(Exemplars):
    def spaces(self) -> frozenset[str]:
        return frozenset({SPACE})

    def text(self, message: MailMessage, space: str) -> str | None:
        return message.subject if space == SPACE else None


class Keeping(Echo):
    exemplars = _Kinds()
    limits = Limits(
        model_calls_per_message=1, model_calls_per_day=10, embeddings_per_day=10
    )


class Mailbox:
    """The messages by id, read-only. One in ``refused`` the service
    refuses to read, as after a right taken away."""

    def __init__(self, *ids: str) -> None:
        self.refused: set[str] = set()
        self.messages = {
            i: MailMessage(
                ref=MessageRef(account_id="acc1", message_id=i), subject=f"Notice {i}"
            )
            for i in ids
        }

    async def message(self, ref: MessageRef) -> MailMessage:
        if ref.message_id in self.refused:
            raise MailboxRefusedError("refused", status=403, reason="forbidden")
        found = self.messages.get(ref.message_id)
        if found is None:
            raise MessageGoneError("gone", status=404, reason="gone")
        return found

    async def thread(self, account_id: str, thread_id: str) -> Thread:
        raise AssertionError("not read")


class Embedder:
    """Answers the vector of the new model, or raises ``error``."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.error: Exception | None = None

    async def embed(self, model: str, text: str) -> Embedding:
        self.texts.append(text)
        if self.error is not None:
            raise self.error
        return Embedding(
            vector=(0.0, 3.0, 4.0), model="embedder-8b", tokens=4, duration_ms=2
        )


@pytest.fixture
def kept(tmp_path: Path) -> Iterator[Store]:
    with Store.open(tmp_path / "keeping.db") as store:
        yield store


def _example(store: Store, message_id: str, space: str = SPACE) -> None:
    store.add_example(
        Example(
            ref=MessageRef(account_id="acc1", message_id=message_id),
            thread_id=f"t-{message_id}",
            space=space,
            model=OLD,
            value=f"Kind {message_id}",
            vector=shortened((1.0, 0.0, 0.0)),
            at=FIRST,
        )
    )


async def _rebuilt(
    store: Store, mailbox: Mailbox, embedder: Embedder, clock: Clock, **values: int
) -> tuple[int, int, int, int]:
    agent = Keeping(settings(embedding_model="embedder"))
    if values:
        agent.limits = Limits(
            model_calls_per_message=1, model_calls_per_day=10, **values
        )
    found = await rebuild(
        agent=agent,
        store=store,
        reader=mailbox,
        embedder=embedder,
        alias="embedder",
        now=clock,
    )
    return found.rebuilt, found.gone, found.skipped, found.left


async def test_examples_of_another_model_are_embedded_anew_with_their_kind(
    kept: Store,
) -> None:
    _example(kept, "m1")
    _example(kept, "m2")
    embedder = Embedder()

    counts = await _rebuilt(kept, Mailbox("m1", "m2"), embedder, Clock())

    assert counts == (2, 0, 0, 0)
    assert embedder.texts == ["Notice m1", "Notice m2"]
    assert {e.model for e in kept.examples_of(SPACE)} == {NEW}
    found = kept.examples(SPACE, NEW)
    assert [(e.value, e.thread_id, e.at) for e in found] == [
        ("Kind m1", "t-m1", FIRST),
        ("Kind m2", "t-m2", FIRST),
    ]
    assert found[0].vector == pytest.approx((0.0, 0.6, 0.8))
    steps = kept.steps(MessageRef(account_id="acc1", message_id="m1"))
    assert [(s.step, s.result) for s in steps] == [("embedding", {"dimensions": 3})]


async def test_a_second_run_changes_nothing(kept: Store) -> None:
    _example(kept, "m1")
    _example(kept, "m2")
    mailbox, embedder, clock = Mailbox("m1", "m2"), Embedder(), Clock()
    await _rebuilt(kept, mailbox, embedder, clock)
    before = kept.examples(SPACE, NEW)
    embedder.texts.clear()

    counts = await _rebuilt(kept, mailbox, embedder, clock)

    # One embedding tells the model in use: the rest is not touched.
    assert counts == (0, 0, 0, 0)
    assert len(embedder.texts) == 1
    assert kept.examples(SPACE, NEW) == before


async def test_a_message_gone_loses_its_examples(kept: Store) -> None:
    _example(kept, "m1")
    _example(kept, "m1", GONE_SPACE)
    _example(kept, "m2")

    counts = await _rebuilt(kept, Mailbox("m2"), Embedder(), Clock())

    assert counts == (1, 1, 0, 0)
    assert kept.count_examples() == 1


async def test_a_space_the_agent_has_no_more_is_left(kept: Store) -> None:
    _example(kept, "m1", GONE_SPACE)

    counts = await _rebuilt(kept, Mailbox("m1"), Embedder(), Clock())

    assert counts == (0, 0, 0, 0)
    assert [e.model for e in kept.examples(GONE_SPACE, OLD)] == [OLD]


async def test_the_daily_limit_stops_it_and_the_next_day_goes_on(
    kept: Store,
) -> None:
    for n in range(3):
        _example(kept, f"m{n}")
    mailbox, embedder, clock = Mailbox("m0", "m1", "m2"), Embedder(), Clock()

    assert await _rebuilt(kept, mailbox, embedder, clock, embeddings_per_day=2) == (
        2,
        0,
        0,
        1,
    )
    clock.advance(seconds=int(timedelta(days=1).total_seconds()))
    assert await _rebuilt(kept, mailbox, embedder, clock, embeddings_per_day=2) == (
        1,
        0,
        0,
        0,
    )
    assert {e.model for e in kept.examples_of(SPACE)} == {NEW}


async def test_a_message_the_service_refuses_is_skipped(kept: Store) -> None:
    _example(kept, "m1")
    _example(kept, "m2")
    mailbox = Mailbox("m1", "m2")
    mailbox.refused = {"m1"}

    counts = await _rebuilt(kept, mailbox, Embedder(), Clock())

    assert counts == (1, 0, 1, 0)
    assert [e.ref.message_id for e in kept.examples(SPACE, OLD)] == ["m1"]
    assert [e.ref.message_id for e in kept.examples(SPACE, NEW)] == ["m2"]


async def test_a_text_the_service_refuses_is_skipped(kept: Store) -> None:
    _example(kept, "m1")
    embedder = Embedder()
    embedder.error = AnswerRefusedError("refused", reason="status")

    counts = await _rebuilt(kept, Mailbox("m1"), embedder, Clock())

    assert counts == (0, 0, 1, 0)
    assert [e.model for e in kept.examples(SPACE, OLD)] == [OLD]


async def test_an_embedding_service_away_ends_the_run(kept: Store) -> None:
    _example(kept, "m1")
    embedder = Embedder()
    embedder.error = GatewayUnavailableError("away")

    with pytest.raises(GatewayUnavailableError):
        await _rebuilt(kept, Mailbox("m1"), embedder, Clock())

    assert [e.model for e in kept.examples(SPACE, OLD)] == [OLD]
