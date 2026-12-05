"""The examples of the state file: kept per message and space, read per
space and embedding model, gone with their message, purged and cut, and
gone from the file once deleted."""

from __future__ import annotations

import base64
from array import array
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.store import Example, Store, path_for
from benethos_mailbox_agents.store.examples import pack, unpack

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
SPACE = "topic:4f2a"
MODEL = "embedder-4b/512"


def _ref(message_id: str) -> MessageRef:
    return MessageRef(account_id="acc", message_id=message_id)


def _example(
    message_id: str,
    *,
    value: str = "Invoice",
    space: str = SPACE,
    model: str = MODEL,
    at: datetime = NOW,
    vector: tuple[float, ...] = (0.5, -0.25, 0.125),
) -> Example:
    return Example(
        ref=_ref(message_id),
        thread_id=f"t-{message_id}",
        space=space,
        model=model,
        value=value,
        vector=vector,
        at=at,
    )


@pytest.fixture
def state_path(tmp_path: Path) -> Path:
    return path_for(tmp_path / "data", "categorization")


@pytest.fixture
def kept(state_path: Path) -> Iterator[Store]:
    with Store.open(state_path) as opened:
        yield opened


def test_an_example_is_kept_and_read_back(kept: Store) -> None:
    kept.add_example(_example("m1"))

    assert kept.examples(SPACE, MODEL) == [_example("m1")]
    assert kept.examples(SPACE, "other/512") == []
    assert kept.examples("other", MODEL) == []
    assert kept.count_examples() == 1


def test_a_vector_is_kept_as_32_bit_floats() -> None:
    vector = (0.1, -1.0, 3.0)

    text = pack(vector)

    assert len(base64.b64decode(text)) == 12
    assert list(unpack(text)) == pytest.approx(vector, rel=1e-6)
    assert unpack(pack((0.5, 0.25))) == array("f", (0.5, 0.25))


def test_an_example_holds_its_vector_as_it_is_stored(kept: Store) -> None:
    """32-bit floats, read back or made anew alike."""
    made = _example("m1", vector=(0.1, -1.0))
    kept.add_example(made)

    assert isinstance(made.vector, array) and made.vector.typecode == "f"
    assert kept.examples(SPACE, MODEL) == [made]


def test_the_vector_stays_out_of_the_repr() -> None:
    assert "0.125" not in repr(_example("m1"))


def test_an_example_of_the_same_message_and_space_replaces_the_one_before(
    kept: Store,
) -> None:
    kept.add_example(_example("m1", value="Invoice"))
    kept.add_example(_example("m1", value="Notice", at=NOW + timedelta(days=1)))
    kept.add_example(_example("m1", space="kind:9c1d"))

    found = kept.examples(SPACE, MODEL)
    assert [(e.value, e.at) for e in found] == [("Notice", NOW + timedelta(days=1))]
    assert kept.count_examples() == 2
    assert kept.count_examples(SPACE) == 1


def test_the_examples_of_a_space_are_found_under_every_model(kept: Store) -> None:
    kept.add_example(_example("m1"))
    kept.add_example(_example("m2", model="embedder-8b/512"))
    kept.add_example(_example("m3", model="embedder-8b/512", space="kind:9c1d"))

    assert [e.ref for e in kept.examples_of(SPACE)] == [_ref("m1"), _ref("m2")]


def test_the_examples_go_with_their_message(kept: Store) -> None:
    kept.add_example(_example("m1"))
    kept.add_example(_example("m1", space="kind:9c1d"))
    kept.add_example(_example("m2"))

    assert kept.delete_examples(_ref("m1")) == 2
    assert [e.ref for e in kept.examples(SPACE, MODEL)] == [_ref("m2")]
    assert kept.delete_examples(_ref("m1")) == 0


def test_old_examples_are_purged(kept: Store) -> None:
    kept.add_example(_example("m1", at=NOW))
    kept.add_example(_example("m2", at=NOW + timedelta(days=2)))

    assert kept.purge_examples(NOW + timedelta(days=1)) == 1
    assert [e.ref for e in kept.examples(SPACE, MODEL)] == [_ref("m2")]


def test_the_messages_of_a_space_are_named_under_any_model(kept: Store) -> None:
    kept.add_example(_example("m1"))
    kept.add_example(_example("m2", model="other/512"))
    kept.add_example(_example("m3", space="kind:9c1d"))

    assert kept.example_refs(SPACE) == {_ref("m1"), _ref("m2")}


def test_a_space_keeps_its_newest_examples(kept: Store) -> None:
    for n in range(5):
        kept.add_example(_example(f"m{n}", at=NOW + timedelta(hours=n)))
    kept.add_example(_example("other", space="kind:9c1d"))

    assert kept.keep_newest_examples(SPACE, 2) == 3
    assert [e.ref for e in kept.examples(SPACE, MODEL)] == [_ref("m3"), _ref("m4")]
    assert kept.count_examples("kind:9c1d") == 1
    assert kept.keep_newest_examples(SPACE, 2) == 0


@pytest.mark.parametrize(
    "delete",
    [
        lambda s: s.delete_examples(_ref("m1")),
        lambda s: s.purge_examples(NOW + timedelta(days=1)),
        lambda s: s.keep_newest_examples(SPACE, 0),
    ],
)
def test_a_deleted_example_leaves_no_vector_in_the_files(
    state_path: Path, delete: object
) -> None:
    # A vector whose stored form is easy to find in the bytes of a file.
    vector = (1.2345678e-30,) * 64
    marker = base64.b64decode(pack(vector))[:16]
    with Store.open(state_path) as store:
        store.add_example(_example("m1", vector=vector))
        assert callable(delete)
        assert delete(store) == 1

    # Read only after the store is closed: Windows keeps an open file locked.
    files = [
        state_path,
        *(state_path.with_name(state_path.name + end) for end in ("-wal", "-shm")),
    ]
    stored = pack(vector).encode("ascii")[:24]
    found = [
        f.name
        for f in files
        if f.exists() and (marker in f.read_bytes() or stored in f.read_bytes())
    ]
    assert found == []
