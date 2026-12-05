"""The examples of an agent embedded anew under the embedding model in use,
with their categories, with no chat call.

Vectors of two embedding models are never compared, so after a change
of the model the examples are not searched any more. Their categories
still hold: only their vectors are of the old model. For each example of
a space the agent still has, whose model is not the one in use, the
message is fetched, the text the agent embeds for that space embedded
anew, and the example stored again with its category, its thread and
its first time, so the retention counts from the decision. The model in
use is the one the first embedding reports. A message gone loses its
examples, a message the mailbox service refuses to read and a text the
embedding service refuses are skipped. Each call is a step ``embedding``
and counts against ``embeddings_per_day``: past it the rest is left for
another day, and a run again goes on where it stopped. An example whose
space the agent has no more is left to the retention. See
docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ..contract import Agent, Reader
from ..errors import AnswerRefusedError, MailboxRefusedError, MessageGoneError
from ..records import MessageRef
from ..store import Example, Store
from .alike import Embedder, embedded
from .model import start_of_day

__all__ = ["Rebuilt", "rebuild"]


@dataclass
class Rebuilt:
    """What a rebuild did, in counts alone."""

    rebuilt: int = 0
    gone: int = 0
    skipped: int = 0
    left: int = 0


async def rebuild(
    *,
    agent: Agent,
    store: Store,
    reader: Reader,
    embedder: Embedder,
    alias: str,
    now: Callable[[], datetime],
) -> Rebuilt:
    """Embed anew the examples of ``agent`` that are not under the model
    ``alias`` names now."""
    counts = Rebuilt()
    current: str | None = None
    gone: set[MessageRef] = set()
    for space in sorted(agent.exemplars.spaces()):
        for example in store.examples_elsewhere(space, ""):
            if example.model == current or example.ref in gone:
                continue
            today = start_of_day(now())
            if store.embeddings_since(today) >= agent.limits.embeddings_per_day:
                counts.left += 1
                continue
            try:
                message = await reader.message(example.ref)
            except MessageGoneError:
                store.delete_examples(example.ref)
                gone.add(example.ref)
                counts.gone += 1
                continue
            except MailboxRefusedError:
                # Refused, as after a right taken away: left to the
                # retention, so a run again does not stop at it.
                counts.skipped += 1
                continue
            text = agent.exemplars.text(message, space)
            if text is None:
                counts.skipped += 1
                continue
            try:
                model, vector = await embedded(
                    embedder, alias, text, store, example.ref, now
                )
            except AnswerRefusedError:
                counts.skipped += 1
                continue
            current = model
            if model == example.model:
                continue
            store.add_example(
                Example(
                    ref=example.ref,
                    thread_id=example.thread_id,
                    space=space,
                    model=model,
                    value=example.value,
                    vector=vector,
                    at=example.at,
                )
            )
            counts.rebuilt += 1
    return counts
