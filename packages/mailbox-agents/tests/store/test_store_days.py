"""One day of the state file: its counts, its actions by how they ended,
and its newest decisions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import Day, DayAction, Store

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


def test_an_empty_day_is_all_naught(tmp_path: Path) -> None:
    with Store.open(tmp_path / "s.db") as store:
        assert store.day(DAY, NEXT, decisions=5) == Day(0, 0, 0, ())
