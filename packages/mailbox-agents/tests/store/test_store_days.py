"""One day of the state file: its counts, its actions by how they ended,
and its newest decisions. A span: what was carried out by its argument,
and the messages that failed."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import Day, DayAction, Done, Store, Unchecked

DAY = datetime(2026, 12, 3, tzinfo=UTC)
NEXT = DAY + timedelta(days=1)


def _ref(number: int) -> MessageRef:
    return MessageRef(account_id="acc1", message_id=f"m{number}")


def _decided(store: Store, ref: MessageRef, at: datetime, label: str) -> None:
    store.add_step(
        ref,
        StepResult(
            step="decision",
            prompt_version="v1",
            model="m",
            result={"label": label, "source": "model"},
            at=at,
        ),
        "alias",
    )


def _filled(path: Path) -> Store:
    store = Store.open(path)
    # The evening before, the day itself and the morning after.
    for number, at in ((1, DAY - timedelta(minutes=1)), (2, DAY), (3, NEXT)):
        store.enqueue(_ref(number), at)
        _decided(store, _ref(number), at, f"label{number}")
    store.enqueue(_ref(4), DAY + timedelta(hours=2))
    _decided(store, _ref(4), DAY + timedelta(hours=3), "label4")
    store.set_state(_ref(4), "failed", DAY + timedelta(hours=4))
    store.set_state(_ref(1), "failed", DAY - timedelta(minutes=1))
    for action, executed, ended in (
        ("send_forward", True, "sent"),
        ("send_forward", True, "sent"),
        ("send_forward", True, None),
        ("hand_over", False, "refused"),
        ("add_keyword", False, None),
    ):
        row = store.add_action(
            _ref(2),
            action=action,
            argument="x",
            before=[],
            stage="full",
            executed=executed,
            now=DAY + timedelta(hours=1),
        )
        if ended:
            store.end_action(row, ended)
    store.add_action(
        _ref(3),
        action="add_keyword",
        argument="x",
        before=[],
        stage="full",
        executed=True,
        now=NEXT,
    )
    return store


def test_a_day_counts_from_its_midnight_up_to_the_next(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        found = store.day(DAY, NEXT)

    assert found == Day(
        taken_up=2,
        decided=2,
        failed=1,
        actions=(
            DayAction("add_keyword", False, None, 1),
            DayAction("hand_over", False, "refused", 1),
            DayAction("send_forward", True, None, 1),
            DayAction("send_forward", True, "sent", 2),
        ),
    )


def test_a_day_names_its_newest_decisions_when_asked(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        found = store.day(DAY, NEXT, decisions=1)
        both = store.day(DAY, NEXT, decisions=5)

    assert [(d.ref, d.result["label"]) for d in found.decisions] == [
        (_ref(4), "label4")
    ]
    assert [d.ref for d in both.decisions] == [_ref(4), _ref(2)]
    assert both.decisions[1].at == DAY


def test_the_decisions_of_some_labels_are_read_apart(tmp_path: Path) -> None:
    """Many decisions of other labels never push them out of the cap."""
    with _filled(tmp_path / "s.db") as store:
        older = store.labelled(DAY, NEXT, labels=frozenset({"label2"}), limit=1)
        both = store.labelled(
            DAY, NEXT, labels=frozenset({"label2", "label4"}), limit=5
        )
        none = store.labelled(DAY, NEXT, labels=frozenset(), limit=5)
        newest = store.day(DAY, NEXT, decisions=1)

    assert [d.ref for d in newest.decisions] == [_ref(4)]
    assert [(d.ref, d.result["label"]) for d in older] == [(_ref(2), "label2")]
    assert [d.ref for d in both] == [_ref(4), _ref(2)]
    assert none == ()


def test_an_empty_day_is_all_naught(tmp_path: Path) -> None:
    with Store.open(tmp_path / "s.db") as store:
        assert store.day(DAY, NEXT, decisions=5) == Day(0, 0, 0, ())


def _carried(store: Store, action: str, argument: str, at: datetime) -> None:
    store.add_action(
        _ref(5),
        action=action,
        argument=argument,
        before=[],
        stage="full",
        executed=True,
        now=at,
    )


def test_a_span_counts_what_was_carried_out_by_its_argument(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        inside = DAY + timedelta(hours=5)
        _carried(store, "add_keyword", "invoices", inside)
        _carried(store, "add_keyword", "invoices", inside)
        _carried(store, "move_to_folder", "Archive/2026", inside)
        _carried(store, "send_forward", "bookkeeping@example.org", inside)
        _carried(store, "add_keyword", "invoices", DAY - timedelta(seconds=1))
        found = store.done(
            DAY, NEXT, named=frozenset({"add_keyword", "move_to_folder"})
        )

    assert found == (
        Done("add_keyword", "invoices", 2),
        Done("move_to_folder", "Archive/2026", 1),
        Done("send_forward", "", 4),
    )
    assert "example.org" not in repr(found)


def test_a_send_counts_as_done_once_it_ended_sent(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        found = store.done(
            DAY, NEXT, named=frozenset(), sent_only=frozenset({"send_forward"})
        )

    # Of the three forwards given to the outbox, two ended sent.
    assert found == (Done("send_forward", "", 2),)


def test_a_span_names_its_failed_messages_newest_first(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        store.enqueue(_ref(6), DAY)
        store.set_state(_ref(6), "failed", DAY + timedelta(hours=6))
        both = store.failures(DAY, NEXT, limit=5)
        one = store.failures(DAY, NEXT, limit=1)
        wider = store.failures(DAY - timedelta(days=1), NEXT, limit=5)

    assert both == (_ref(6), _ref(4))
    assert one == (_ref(6),)
    assert wider == (_ref(6), _ref(4), _ref(1))


def _held(
    store: Store,
    number: int,
    action: str,
    argument: str,
    at: datetime,
    held: str | None = "sender_check",
) -> None:
    store.add_action(
        _ref(number),
        action=action,
        argument=argument,
        before=[],
        stage="full",
        executed=held is None,
        now=at,
        held=held,
    )


def test_a_span_names_what_waits_for_the_sender_check(tmp_path: Path) -> None:
    hour = timedelta(hours=1)
    with _filled(tmp_path / "s.db") as store:
        _held(store, 5, "add_keyword", "agent-bank", DAY + 2 * hour)
        _held(store, 6, "hand_over", "bookkeeper", DAY + 3 * hour)
        _held(store, 7, "draft_forward", "inline:books@example.org", DAY + 4 * hour)
        _held(store, 8, "add_keyword", "agent-bank", DAY + 5 * hour, held="stage")
        _held(store, 9, "add_keyword", "agent-bank", DAY - hour)
        # Held first, carried out later: it no longer waits.
        _held(store, 10, "add_keyword", "agent-bank", DAY + 6 * hour)
        _held(store, 10, "add_keyword", "agent-bank", DAY + 7 * hour, held=None)
        named = frozenset({"add_keyword"})
        found = store.unchecked(DAY, NEXT, named=named, limit=5)
        newest = store.unchecked(DAY, NEXT, named=named, limit=1)

    assert found == (
        Unchecked(_ref(7), "draft_forward", "", DAY + 4 * hour),
        Unchecked(_ref(6), "hand_over", "", DAY + 3 * hour),
        Unchecked(_ref(5), "add_keyword", "agent-bank", DAY + 2 * hour),
    )
    assert newest == found[:1]
    assert "example.org" not in repr(found)
