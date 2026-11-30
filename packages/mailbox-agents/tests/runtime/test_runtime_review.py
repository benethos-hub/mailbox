"""What a review shows of an agent's messages: the subjects and senders
of a whole list read in one go, a message the service does not find
shown without them, and a refusal of them all as one of a single
message."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from benethos_mailbox_agents.errors import MailboxRefusedError
from benethos_mailbox_agents.records import Headline, MessageRef
from benethos_mailbox_agents.runtime.review import collect
from benethos_mailbox_agents.store import Store

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


class _Reader:
    """Answers every message but ``gone``, and counts how it was asked.
    ``refused`` names the accounts refused, ``status`` how."""

    def __init__(self, *refused: str, status: int = 403) -> None:
        self.asked: list[int] = []
        self.single = 0
        self.refused = set(refused)
        self.status = status

    async def headline(self, ref: MessageRef) -> Headline:
        self.single += 1
        return Headline(ref=ref, subject=ref.message_id)

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        self.asked.append(len(refs))
        if refs[0].account_id in self.refused:
            raise MailboxRefusedError("refused", status=self.status, reason="refused")
        return {
            ref: Headline(ref=ref, subject=ref.message_id)
            for ref in refs
            if ref.message_id != "gone"
        }


def _store(path: Path, ids: list[str], account_id: str = "acc1") -> Store:
    store = Store.open(path)
    _add(store, ids, account_id)
    return store


def _add(store: Store, ids: list[str], account_id: str) -> None:
    for number, message_id in enumerate(ids):
        ref = MessageRef(account_id=account_id, message_id=message_id)
        store.enqueue(ref, NOW - timedelta(minutes=number))


async def test_a_list_asks_for_its_headlines_once(tmp_path: Path) -> None:
    ids = [f"m{n}" for n in range(25)] + ["gone"]
    reader = _Reader()
    with _store(tmp_path / "state.db", ids) as store:
        entries = await collect(store, reader, limit=50)

    assert (reader.asked, reader.single) == ([26], 0)
    shown = {e.row.ref.message_id: e.message for e in entries}
    assert len(shown) == 26
    assert shown["gone"] is None
    assert shown["m3"] is not None and shown["m3"].subject == "m3"


async def test_a_refusal_of_them_all_shows_the_ids(tmp_path: Path) -> None:
    reader = _Reader("acc1")
    with _store(tmp_path / "state.db", ["m1", "m2"]) as store:
        entries = await collect(store, reader, limit=50)

    assert [e.message for e in entries] == [None, None]


async def test_an_empty_list_asks_for_nothing(tmp_path: Path) -> None:
    reader = _Reader()
    with _store(tmp_path / "state.db", []) as store:
        assert await collect(store, reader, limit=50) == []

    assert reader.asked == []


async def test_a_refused_account_leaves_the_others_their_headlines(
    tmp_path: Path,
) -> None:
    reader = _Reader("acc2")
    with _store(tmp_path / "state.db", ["m1"]) as store:
        _add(store, ["n1"], "acc2")
        entries = await collect(store, reader, limit=50)

    shown = {e.row.ref.message_id: e.message for e in entries}
    assert shown["n1"] is None
    assert shown["m1"] is not None and shown["m1"].subject == "m1"
    assert reader.asked == [1, 1]


async def test_a_refused_token_asks_once(tmp_path: Path) -> None:
    reader = _Reader("acc1", "acc2", status=401)
    with _store(tmp_path / "state.db", ["m1"]) as store:
        _add(store, ["n1"], "acc2")
        entries = await collect(store, reader, limit=50)

    assert [e.message for e in entries] == [None, None]
    assert reader.asked == [1]
