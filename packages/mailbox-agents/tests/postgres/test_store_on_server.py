"""The state of an agent in a database of its own on PostgreSQL: the
methods of the store as on a file, one writer, the schema of the role
made where it is missing, a reader at the schema of this version."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from benethos_mailbox_agents.errors import StateInUseError
from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import (
    SCHEMA_VERSION,
    Done,
    Narrowed,
    Position,
    Store,
    Unchecked,
)

from ..agents_helpers import profile
from ..postgres_helpers import connect, instance

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
REF = MessageRef(account_id="acc", message_id="m1")
FAILED = MessageRef(account_id="acc", message_id="m2")


def test_the_store_on_a_server_keeps_what_a_file_keeps() -> None:
    with instance() as server:
        with Store.open_server(server) as store:
            assert store.migrated is not None
            assert store.version == SCHEMA_VERSION
            assert store.enqueue(REF, NOW)
            assert not store.enqueue(REF, NOW)
            assert [row.ref for row in store.due(NOW, 10)] == [REF]
            store.set_state(REF, "done", NOW, attempts=1)
            assert store.enqueue(REF, NOW, again=True)
            store.add_step(
                REF,
                StepResult(step="decision", result={"label": "invoice"}, at=NOW),
                "alias",
            )
            first = store.add_action(
                REF,
                action="add_keyword",
                argument="agent-x",
                before=[],
                stage="shadow",
                executed=False,
                now=NOW,
                held="stage",
            )
            assert (
                store.add_action(
                    REF,
                    action="add_keyword",
                    argument="agent-y",
                    before=[],
                    stage="shadow",
                    executed=True,
                    now=NOW,
                )
                == first + 1
            )
            store.open_item(REF, "t1", NOW, NOW)
            store.record_keyword_stage(REF, "suggest")
            assert store.due_items(NOW + timedelta(days=1), "suggest") == []
            assert len(store.due_items(NOW + timedelta(days=1), "full")) == 1
            store.add_call(REF, {"m": 1}, {"a": 2}, NOW)
            assert store.purge_calls(NOW + timedelta(days=1)) == 1
            store.enqueue(FAILED, NOW)
            store.set_state(FAILED, "failed", NOW)
            store.add_action(
                FAILED,
                action="add_keyword",
                argument="agent-z",
                before=[],
                stage="full",
                executed=False,
                now=NOW,
                held="sender_check",
            )
            store.set_cursor("token-1", NOW)
            store.set_progress(NOW)
            store.set_profile(profile(NOW))

        found = Store.read_server(server)
        assert found is not None
        with found as reader:
            assert reader.cursor() == "token-1"
            assert reader.progress() == NOW
            assert reader.labels_since(NOW) == {"invoice": 1}
            span = (NOW, NOW + timedelta(days=7))
            asks = reader.labelled(*span, labels=frozenset({"invoice"}), limit=5)
            assert [d.ref for d in asks] == [REF]
            assert reader.labelled(*span, labels=frozenset({"other"}), limit=5) == ()
            assert reader.done(*span, named=frozenset({"add_keyword"})) == (
                Done("add_keyword", "agent-y", 1),
            )
            named = frozenset({"add_keyword"})
            assert reader.unchecked(*span, named=named, limit=5) == (
                Unchecked(FAILED, "add_keyword", "agent-z", NOW),
            )
            assert reader.counts()["pending"] == 1
            assert reader.profile() == profile(NOW)
            assert [(a.argument, a.held) for a in reader.actions(REF)] == [
                ("agent-x", "stage"),
                ("agent-y", None),
            ]


def test_a_list_narrowed_on_a_server_reads_as_on_a_file() -> None:
    """The keyword, the label and source of the newest decision, the
    count, the choices and a page from a position, read with the cast of
    a result as JSON that PostgreSQL needs."""
    with instance() as server:
        with Store.open_server(server) as store:
            for ref in (REF, FAILED):
                store.enqueue(ref, NOW)
            for label in ("other", "invoice"):
                store.add_step(
                    REF,
                    StepResult(
                        step="decision",
                        result={"label": label, "source": "model"},
                        at=NOW,
                    ),
                    "alias",
                )
            store.set_state(REF, "decided", NOW)
            store.set_state(FAILED, "failed", NOW)
            for ref, keyword in (
                (REF, "agent-x"),
                (REF, "agent-x"),
                (FAILED, "agent-z"),
            ):
                store.add_action(
                    ref,
                    action="add_keyword",
                    argument=keyword,
                    before=[],
                    stage="full",
                    executed=False,
                    now=NOW,
                )
            assert store.keyword_counts() == {"agent-x": 1, "agent-z": 1}
            assert store.label_counts() == {"invoice": 1}
            assert [r.ref for r in store.listed(Narrowed(label="invoice"), 5)] == [REF]
            assert store.listed(Narrowed(label="other"), 5) == []
            assert [r.ref for r in store.listed(Narrowed(source="model"), 5)] == [REF]
            assert [r.ref for r in store.listed(Narrowed(keyword="agent-z"), 5)] == [
                FAILED
            ]
            assert store.matching(Narrowed(no_keyword=True)) == 0
            first = store.listed(Narrowed(), 1)[0]
            after = Position(first.created, first.ref.account_id, first.ref.message_id)
            assert first.ref == FAILED
            assert [r.ref for r in store.listed(Narrowed(before=after), 5)] == [REF]


def test_the_newer_neighbour_on_a_server_reads_as_on_a_file() -> None:
    """The mirror of a page from a position, the narrowed and the whole
    list, with rows of the same time split by their ids."""
    with instance() as server:
        with Store.open_server(server) as store:
            for ref in (REF, FAILED):
                store.enqueue(ref, NOW)
            store.add_step(
                FAILED,
                StepResult(
                    step="decision",
                    result={"label": "invoice", "source": "model"},
                    at=NOW,
                ),
                "alias",
            )
            store.set_state(FAILED, "failed", NOW)
            older = store.message(REF)
            newest = store.message(FAILED)
            assert older is not None and newest is not None
            at_older = Position(older.created, REF.account_id, REF.message_id)
            at_newest = Position(newest.created, FAILED.account_id, FAILED.message_id)
            found = store.newer(Narrowed(), at_older)
            assert found is not None and found.ref == FAILED
            assert store.newer(Narrowed(), at_newest) is None
            labelled = store.newer(Narrowed(label="invoice"), at_older)
            assert labelled is not None and labelled.ref == FAILED
            assert store.newer(Narrowed(label="other"), at_older) is None


def test_one_writer_per_database() -> None:
    with instance() as server, Store.open_server(server):
        with pytest.raises(StateInUseError, match="another agent runs"):
            Store.open_server(server)


def test_the_schema_of_the_role_is_made_by_the_instance() -> None:
    with instance() as server:
        Store.open_server(server).close()
        with connect(server.database) as conn:
            owner = conn.execute(
                "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = %s",
                (server.role,),
            ).fetchone()
        assert owner == (server.role,)


def test_a_reader_finds_no_state_before_the_first_start() -> None:
    with instance() as server:
        assert Store.read_server(server) is None
