"""The id mapping store, the same tests for both implementations."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from benethos_mailbox_service.data.models import Account, ProviderType
from benethos_mailbox_service.data.storage import (
    Database,
    IndexChanges,
    IndexEntry,
    MessageIndexRepository,
    repositories_on,
)

from .index_helpers import ACC, entry


def test_add_and_find(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(1), entry(2, "f_sent", "<2@x>")])
    assert index.get(ACC, "msg_2") == entry(2, "f_sent", "<2@x>")
    assert index.get(ACC, "msg_9") is None
    assert index.get("acc_2", "msg_1") is None
    assert index.by_native(ACC, ["n1", "n7"]) == {"n1": entry(1)}
    assert index.in_folders(ACC, ["f_sent"]) == [entry(2, "f_sent", "<2@x>")]


def test_a_known_native_id_keeps_its_entry(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(1)])
    index.add(ACC, [IndexEntry(id="msg_other", native_id="n1", folder_id="f_inbox")])
    assert index.by_native(ACC, ["n1"])["n1"].id == "msg_1"
    assert index.get(ACC, "msg_other") is None


def test_a_known_id_keeps_its_entry(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(1)])
    index.add(ACC, [IndexEntry(id="msg_1", native_id="n5", folder_id="f_b")])
    assert index.get(ACC, "msg_1") == entry(1)
    assert index.by_native(ACC, ["n5"]) == {}


def test_relocating_an_unknown_id_changes_nothing(
    index: MessageIndexRepository,
) -> None:
    index.add(ACC, [entry(1)])
    index.relocate(ACC, IndexEntry(id="msg_9", native_id="n1", folder_id="f_b"))
    assert index.get(ACC, "msg_9") is None
    assert index.by_native(ACC, ["n1"])["n1"].id == "msg_1"


def test_apply_one_pass(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(1), entry(2), entry(3)])
    moved = IndexEntry(
        id="msg_2", native_id="n20", folder_id="f_archive", header="<2@x>"
    )
    index.apply(
        ACC,
        IndexChanges(
            added=[entry(4, "f_archive")],
            updated=[moved],
            removed=["msg_3"],
            states={"f_inbox": "1.5.1", "f_archive": "1.3.2"},
        ),
    )
    assert index.get(ACC, "msg_3") is None
    assert index.get(ACC, "msg_2") == moved
    assert sorted(e.id for e in index.in_folders(ACC, ["f_archive"])) == [
        "msg_2",
        "msg_4",
    ]
    assert index.folder_states(ACC) == {"f_inbox": "1.5.1", "f_archive": "1.3.2"}

    index.apply(ACC, IndexChanges(states={"f_inbox": "1.6.1"}))
    assert index.folder_states(ACC) == {"f_inbox": "1.6.1"}


def test_an_update_takes_its_native_id_from_another_entry(
    index: MessageIndexRepository,
) -> None:
    # A listing gave the moved message a fresh entry before the sync saw the
    # move. The older id wins.
    index.add(
        ACC, [entry(1), IndexEntry(id="msg_new", native_id="n9", folder_id="f_b")]
    )
    index.apply(
        ACC,
        IndexChanges(updated=[IndexEntry(id="msg_1", native_id="n9", folder_id="f_b")]),
    )
    assert index.by_native(ACC, ["n9"])["n9"].id == "msg_1"
    assert index.get(ACC, "msg_new") is None


def test_in_folders_keeps_the_order_across_chunks(
    index: MessageIndexRepository, in_chunks: Callable[[int], None]
) -> None:
    in_chunks(2)
    folders = ["f_a", "f_b", "f_c", "f_d", "f_e"]
    index.add(ACC, [entry(n, folders[n % 5]) for n in range(10)])
    found = index.in_folders(ACC, folders)
    assert [e.id for e in found] == [f"msg_{n}" for n in range(10)]


def test_many_native_ids_at_once(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(n) for n in range(1200)])
    assert len(index.by_native(ACC, [f"n{n}" for n in range(1200)])) == 1200
    assert len(index.in_folders(ACC, ["f_inbox"])) == 1200


def test_an_id_with_a_nul_is_not_there(index: MessageIndexRepository) -> None:
    """A caller names it in a body. PostgreSQL would refuse the question."""
    index.add(ACC, [entry(1)])
    assert index.get(ACC, "msg_1\x00") is None
    assert list(index.by_native(ACC, ["n1", "n\x00"])) == ["n1"]


def test_forget_account(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(1)])
    index.add("acc_2", [entry(1)])
    index.apply(ACC, IndexChanges(states={"f_inbox": "s"}))
    index.forget_account(ACC)
    assert index.get(ACC, "msg_1") is None
    assert index.folder_states(ACC) == {}
    assert index.get("acc_2", "msg_1") == entry(1)


def test_deleting_an_account_drops_its_entries(tmp_path: Path) -> None:
    db = Database(tmp_path / "cascade.db")
    accounts = repositories_on(db).accounts
    accounts.add(Account(id=ACC, provider=ProviderType.IMAP, email="a@example.com"))
    index = repositories_on(db).index
    index.add(ACC, [entry(1)])
    index.apply(ACC, IndexChanges(states={"f_inbox": "s"}))
    accounts.delete(ACC)
    assert index.get(ACC, "msg_1") is None
    assert index.folder_states(ACC) == {}
    db.close()


def test_entries_by_their_header(index: MessageIndexRepository) -> None:
    index.add(ACC, [entry(1, header="<1@x>"), entry(2, "f_sent", "<2@x>"), entry(3)])
    assert index.with_header(ACC, ["<2@x>", "<9@x>"]) == [entry(2, "f_sent", "<2@x>")]
    assert index.with_header(ACC, []) == []
    assert index.with_header("acc_2", ["<1@x>"]) == []


def test_the_folders_that_hold_an_entry(index: MessageIndexRepository) -> None:
    assert index.folders(ACC) == set()
    index.add(ACC, [entry(1), entry(2, "f_sent"), entry(3, "f_sent")])
    assert index.folders(ACC) == {entry(1).folder_id, "f_sent"}
    index.drop(ACC, "msg_2")
    index.drop(ACC, "msg_3")
    assert index.folders(ACC) == {entry(1).folder_id}
    assert index.folders("acc_2") == set()
