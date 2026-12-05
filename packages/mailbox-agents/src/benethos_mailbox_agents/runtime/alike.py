"""Earlier decisions alike: the runtime's side of comparing a mail with the
decisions of the model before it.

A text is turned into a vector by the embedding model the settings name,
once per attempt, counted against ``embeddings_per_day`` and recorded as
a step ``embedding`` with its model, tokens and duration, never the
vector or the text. The vector is cut to its first 512 numbers and made
of length 1 anew, so alike is the dot product of two vectors. It is
searched among the examples of a space under the model key: the name the
gateway reports, with the number of dimensions, so a changed name or
length starts with none. LiteLLM reports the alias, so a new model
behind the same alias keeps the key: a new model needs a new alias. The
examples are read from the store once
per space and kept in memory, added to and cut with the store. A vector
stands for the text of a mail: it is never logged.
See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from ..contract import Agent, AlikeTerms, Limits, Neighbour
from ..errors import AnswerRefusedError, GatewayUnavailableError
from ..llm.gateway import Embedding
from ..records import Decision, MailMessage, MessageRef, StepResult
from ..settings import Settings
from ..store import Example, Store
from .model import InFlight, start_of_day

__all__ = [
    "DIMENSIONS",
    "Embedder",
    "ExampleIndex",
    "Examples",
    "Likeness",
    "embedded",
    "shortened",
]

# The numbers of a vector kept: as good as the whole of 2560, measured
# 2026-12-05 on Qwen3-Embedding-4B.
DIMENSIONS = 512


class Embedder(Protocol):
    """What turns a text into a vector: the gateway."""

    async def embed(self, model: str, text: str) -> Embedding:
        """The vector of ``text`` by the embedding model ``model`` names."""


def shortened(vector: tuple[float, ...]) -> tuple[float, ...]:
    """The first ``DIMENSIONS`` numbers of ``vector``, of length 1 anew.
    A shorter vector is kept whole, one of only zeros as it is."""
    cut = vector[:DIMENSIONS]
    length = math.sqrt(sum(x * x for x in cut))
    if length == 0:
        return cut
    return tuple(x / length for x in cut)


async def embedded(
    embedder: Embedder,
    alias: str,
    text: str,
    store: Store,
    ref: MessageRef,
    now: Callable[[], datetime],
) -> tuple[str, tuple[float, ...]]:
    """The model in use and the shortened vector of ``text``, its call
    recorded as a step ``embedding`` of ``ref`` without the vector or the
    text. A refusal or an embedding service away raises."""
    reply = await embedder.embed(alias, text)
    vector = shortened(reply.vector)
    store.add_step(
        ref,
        StepResult(
            step="embedding",
            model=reply.model,
            result={"dimensions": len(vector)},
            tokens_in=reply.tokens,
            duration_ms=reply.duration_ms,
            at=now(),
        ),
        alias,
    )
    return f"{reply.model}/{len(vector)}", vector


def _alike(one: Sequence[float], other: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(one, other, strict=False))


@dataclass(frozen=True, slots=True)
class _Kept:
    ref: MessageRef
    thread_id: str | None
    value: str
    vector: Sequence[float] = field(repr=False)


class ExampleIndex:
    """The examples of each space and model, read from the store once and
    kept in memory, added to and cut with it. One per step runner."""

    def __init__(self, store: Store) -> None:
        self._store = store
        self._found: dict[tuple[str, str], list[_Kept]] = {}

    def of(self, space: str, model: str) -> list[_Kept]:
        key = (space, model)
        if key not in self._found:
            self._found[key] = [
                _Kept(e.ref, e.thread_id, e.value, e.vector)
                for e in self._store.examples(space, model)
            ]
        return self._found[key]

    def add(self, example: Example) -> None:
        """Keep ``example``, in place of one of its message and space."""
        self._store.add_example(example)
        for (space, _), kept in self._found.items():
            if space == example.space:
                kept[:] = [k for k in kept if k.ref != example.ref]
        found = self._found.get((example.space, example.model))
        if found is not None:
            found.append(
                _Kept(example.ref, example.thread_id, example.value, example.vector)
            )

    def forget(self, ref: MessageRef) -> None:
        """The examples of a message gone, in every space."""
        if self._store.delete_examples(ref):
            for kept in self._found.values():
                kept[:] = [k for k in kept if k.ref != ref]

    def purge(self, now: datetime, settings: Settings) -> None:
        """The examples past the retention gone, and those of a space
        beyond the newest the settings keep. Those in memory are cut to
        the messages left, without reading a vector again."""
        before = now - timedelta(days=settings.alike_retention_days)
        removed = self._store.purge_examples(before)
        for space in self._store.example_spaces():
            removed += self._store.keep_newest_examples(space, settings.alike_examples)
        if not removed:
            return
        left: dict[str, set[MessageRef]] = {}
        for (space, _), kept in self._found.items():
            if space not in left:
                left[space] = self._store.example_refs(space)
            kept[:] = [k for k in kept if k.ref in left[space]]


class Likeness:
    """The earlier decisions alike of one attempt at one message, and the
    vectors it embedded for the examples of the decision."""

    def __init__(
        self,
        *,
        embedder: Embedder | None,
        model: str | None,
        away: Callable[[], GatewayUnavailableError | None],
        index: ExampleIndex,
        store: Store,
        ref: MessageRef,
        limits: Limits,
        now: Callable[[], datetime],
        terms: AlikeTerms,
        in_flight: InFlight,
    ) -> None:
        self.terms = terms
        self._in_flight = in_flight
        self._embedder = embedder
        self._model = model
        self._away = away
        self._index = index
        self._store = store
        self._ref = ref
        self._limits = limits
        self._now = now
        # Per text its model in use and its vector, None where none came.
        self._vectors: dict[str, tuple[str, tuple[float, ...]] | None] = {}
        # Per space the text it was asked for.
        self._texts: dict[str, str] = {}

    async def neighbours(
        self, space: str, text: str, *, least: float, thread_id: str | None
    ) -> list[Neighbour]:
        found = await self._vector(text)
        if found is None:
            return []
        self._texts[space] = text
        model, vector = found
        near = []
        for kept in self._index.of(space, model):
            if kept.ref == self._ref or (thread_id and kept.thread_id == thread_id):
                continue
            similarity = _alike(vector, kept.vector)
            if similarity >= least:
                near.append(Neighbour(kept.ref.message_id, kept.value, similarity))
        return sorted(near, key=lambda n: -n.similarity)

    def vector_for(self, space: str) -> tuple[str, tuple[float, ...]] | None:
        """The model in use and the vector of the text ``space`` was asked
        for in this attempt, None when there is none."""
        text = self._texts.get(space)
        return None if text is None else self._vectors.get(text)

    async def _vector(self, text: str) -> tuple[str, tuple[float, ...]] | None:
        if text in self._vectors:
            return self._vectors[text]
        if self._embedder is None or not self._model:
            return None
        error = self._away()
        if error is not None:
            raise error
        today = start_of_day(self._now())
        made = self._store.embeddings_since(today) + self._in_flight.count
        if made >= self._limits.embeddings_per_day:
            self._vectors[text] = None
            return None
        self._in_flight.count += 1
        try:
            found = await embedded(
                self._embedder, self._model, text, self._store, self._ref, self._now
            )
        except AnswerRefusedError:
            # A text the service refuses leaves the mail to the model.
            self._vectors[text] = None
            return None
        finally:
            self._in_flight.count -= 1
        self._vectors[text] = found
        return found


class Examples:
    """The examples of one step runner: the likeness of each attempt, the
    examples a decision of the model leaves, and their end."""

    def __init__(
        self,
        *,
        agent: Agent,
        store: Store,
        embedder: Embedder | None,
        now: Callable[[], datetime],
        away: Callable[[], GatewayUnavailableError | None],
    ) -> None:
        self._agent = agent
        self._store = store
        self._embedder = embedder
        self._now = now
        self._away = away
        self.index = ExampleIndex(store)
        # The embeddings under way, for the daily limit when the loop
        # decides several messages at once.
        self._in_flight = InFlight()

    def attempt(self, ref: MessageRef) -> Likeness:
        """The likeness of one attempt at ``ref``. Without an embedding
        model in the settings it finds none and calls nothing."""
        settings = self._agent.settings
        return Likeness(
            embedder=self._embedder,
            model=self._agent.settings.embedding_model,
            away=self._away,
            index=self.index,
            store=self._store,
            ref=ref,
            limits=self._agent.limits,
            now=self._now,
            terms=AlikeTerms(
                threshold=settings.alike_threshold,
                neighbours=settings.alike_neighbours,
                check_percent=settings.alike_check_percent,
            ),
            in_flight=self._in_flight,
        )

    def keep(self, message: MailMessage, decided: Decision, likeness: Likeness) -> None:
        """The examples of a decision of the model that the check did not
        refuse, as the agent names them, each with the vector of its space
        in this attempt. A space without one keeps nothing."""
        if decided.source != "model" or not decided.actionable:
            return
        for exemplar in self._agent.exemplars.of(decided):
            found = likeness.vector_for(exemplar.space)
            if found is None:
                continue
            model, vector = found
            self.index.add(
                Example(
                    ref=message.ref,
                    thread_id=message.thread_id,
                    space=exemplar.space,
                    model=model,
                    value=exemplar.value,
                    vector=vector,
                    at=self._now(),
                )
            )

    def forget(self, ref: MessageRef) -> None:
        """The examples of a message found gone."""
        self.index.forget(ref)

    def purge(self, now: datetime) -> None:
        """The examples past the retention and beyond the cap gone."""
        self.index.purge(now, self._agent.settings)
