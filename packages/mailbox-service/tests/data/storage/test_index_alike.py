"""The id mapping store in memory and the one in SQL hold the same after
the same operations, whatever their order: each test of one behaviour
runs on both, and a sequence nobody wrote down finds where they differ."""

from __future__ import annotations

import random
from collections.abc import Callable
from itertools import count

from benethos_mailbox_service.data.storage import (
    IndexChanges,
    IndexEntry,
    InMemoryMessageIndexRepository,
    MessageIndexRepository,
    ThreadChain,
)

from .index_helpers import ACC

SEEDS = 12
OPERATIONS = 24
FOLDERS = ("inbox", "sent", "work")
# Few enough that messages meet in a place, and threads in a header.
IDS = [f"msg_{n}" for n in range(12)]
PLACES = [f"native_{n}" for n in range(14)]
HEADERS = [f"<{n}@x>" for n in range(10)]

Operation = Callable[[MessageIndexRepository], object]


def _entry(made: random.Random) -> IndexEntry:
    return IndexEntry(
        id=made.choice(IDS),
        native_id=made.choice(PLACES),
        folder_id=made.choice(FOLDERS),
        header=made.choice([None, *HEADERS]),
    )


def _operation(made: random.Random, name: str) -> Operation:
    """One change, the same whichever store it is made on."""
    which = made.choice(("add", "add", "thread", "thread", "thread", "more"))
    if which == "add":
        entries = [_entry(made) for _ in range(made.randint(1, 3))]
        return lambda store: store.add(ACC, entries)
    if which == "thread":
        chains = [
            ThreadChain(
                made.choice(IDS), tuple(made.sample(HEADERS, made.randint(0, 3)))
            )
            for _ in range(made.randint(1, 3))
        ]

        def thread(store: MessageIndexRepository) -> object:
            numbers = count(1)
            return store.thread(ACC, chains, lambda: f"thr_{name}_{next(numbers)}")

        return thread
    entry, gone = _entry(made), made.choice(IDS)
    if made.random() < 0.4:
        return lambda store: store.relocate(ACC, entry)
    if made.random() < 0.4:
        return lambda store: store.drop(ACC, gone)
    changes = IndexChanges(
        added=[_entry(made)],
        updated=[entry],
        removed=[gone],
        states={made.choice(FOLDERS): name},
    )
    return lambda store: store.apply(ACC, changes)


def _entries(store: MessageIndexRepository) -> dict[str, IndexEntry]:
    """Every entry, with its place and its thread."""
    return {entry.id: entry for entry in store.in_folders(ACC, FOLDERS)}


def _held(store: MessageIndexRepository) -> dict[str, object]:
    """What the store answers of the account, by every way to ask."""
    threads = store.threads_of(ACC, IDS)
    return {
        "entries": {i: store.get(ACC, i) for i in IDS},
        "folders": store.folders(ACC),
        "by place": store.by_native(ACC, PLACES),
        "by header": {e.id for e in store.with_header(ACC, HEADERS)},
        "threads": threads,
        "in threads": {
            t: {e.id for e in store.in_thread(ACC, t)} for t in set(threads.values())
        },
        "without a thread": {e.id for e in store.unthreaded(ACC, len(IDS))},
        "states": store.folder_states(ACC),
    }


def test_both_stores_hold_the_same_after_any_sequence(
    index: MessageIndexRepository,
) -> None:
    for seed in range(SEEDS):
        made = random.Random(seed)
        twin = InMemoryMessageIndexRepository()
        index.forget_account(ACC)
        for step in range(OPERATIONS):
            operation = _operation(made, f"{seed}_{step}")
            assert operation(index) == operation(twin), (seed, step)
            assert _entries(index) == _entries(twin), (seed, step)
        assert _held(index) == _held(twin), seed
