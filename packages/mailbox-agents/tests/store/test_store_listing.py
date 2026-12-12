"""The messages narrowed for a list: by state, by a keyword recorded, by
none, by the label and the source of the newest decision, a page at a
time from a position, the count of matches and the choices to narrow by."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import MessageRow, Narrowed, Position, Store

START = datetime(2026, 12, 3, 8, 0, tzinfo=UTC)


def _ref(number: int, account: str = "acc1") -> MessageRef:
    return MessageRef(account_id=account, message_id=f"m{number}")


def _decided(
    store: Store, ref: MessageRef, label: str, source: str, at: datetime
) -> None:
    store.add_step(
        ref,
        StepResult(
            step="decision",
            prompt_version="v1",
            model="m",
            result={"label": label, "source": source},
            at=at,
        ),
        "alias",
    )


def _keyword(store: Store, ref: MessageRef, keyword: str, *, executed: bool) -> None:
    store.add_action(
        ref,
        action="add_keyword",
        argument=keyword,
        before=[],
        stage="full",
        executed=executed,
        now=START,
    )


def _filled(path: Path) -> Store:
    """m1 to m7, each a minute after the one before: m1 decided with
    agent-a, m2 with agent-b, m3 with both, m4 decided without a keyword,
    m5 failed, m6 pending, m7 decided twice, first invoice by the rules,
    then other by the model, with agent-a recorded but not carried out."""
    store = Store.open(path)
    for number in range(1, 8):
        store.enqueue(_ref(number), START + timedelta(minutes=number))
    for number, label, source in (
        (1, "invoice", "model"),
        (2, "invoice", "baseline"),
        (3, "other", "model"),
        (4, "other", "baseline"),
        (7, "invoice", "baseline"),
        (7, "other", "model"),
    ):
        _decided(store, _ref(number), label, source, START)
        store.set_state(_ref(number), "decided", START)
    store.set_state(_ref(3), "done", START)
    store.set_state(_ref(5), "failed", START)
    _keyword(store, _ref(1), "agent-a", executed=True)
    _keyword(store, _ref(2), "agent-b", executed=True)
    _keyword(store, _ref(3), "agent-a", executed=True)
    _keyword(store, _ref(3), "agent-b", executed=True)
    _keyword(store, _ref(7), "agent-a", executed=False)
    return store


def _numbers(rows: list[MessageRow]) -> list[int]:
    return [int(row.ref.message_id[1:]) for row in rows]


def test_each_filter_narrows_the_list_alone(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        assert _numbers(store.listed(Narrowed(), 50)) == [7, 6, 5, 4, 3, 2, 1]
        assert _numbers(store.listed(Narrowed(state="decided"), 50)) == [7, 4, 2, 1]
        assert _numbers(store.listed(Narrowed(keyword="agent-a"), 50)) == [7, 3, 1]
        assert _numbers(store.listed(Narrowed(keyword="agent-b"), 50)) == [3, 2]
        assert _numbers(store.listed(Narrowed(no_keyword=True), 50)) == [4]
        assert _numbers(store.listed(Narrowed(label="invoice"), 50)) == [2, 1]
        assert _numbers(store.listed(Narrowed(label="other"), 50)) == [7, 4, 3]
        assert _numbers(store.listed(Narrowed(source="baseline"), 50)) == [4, 2]
        assert _numbers(store.listed(Narrowed(source="model"), 50)) == [7, 3, 1]


def test_the_filters_hold_together(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        both = Narrowed(keyword="agent-a", label="other")
        assert _numbers(store.listed(both, 50)) == [7, 3]
        assert store.matching(both) == 2
        three = Narrowed(keyword="agent-a", label="other", source="model", state="done")
        assert _numbers(store.listed(three, 50)) == [3]
        assert (
            _numbers(store.listed(Narrowed(state="failed", no_keyword=True), 50)) == []
        )


def test_without_a_keyword_leaves_out_what_has_no_decision(tmp_path: Path) -> None:
    """A failed or a pending message is never one decided without a
    keyword, though none is recorded for it."""
    with _filled(tmp_path / "s.db") as store:
        found = _numbers(store.listed(Narrowed(no_keyword=True), 50))

    assert 5 not in found and 6 not in found


def test_a_second_page_starts_after_the_last_row_of_the_first(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        first = store.listed(Narrowed(), 3)
        last = first[-1]
        after = Position(last.created, last.ref.account_id, last.ref.message_id)
        second = store.listed(Narrowed(before=after), 3)
        last = second[-1]
        after = Position(last.created, last.ref.account_id, last.ref.message_id)
        third = store.listed(Narrowed(before=after), 3)

    assert _numbers(first) == [7, 6, 5]
    assert _numbers(second) == [4, 3, 2]
    assert _numbers(third) == [1]


def test_rows_of_the_same_time_are_split_by_their_ids(tmp_path: Path) -> None:
    """Rows taken up at the same moment fall on both sides of a page
    border, and none shows twice or goes missing."""
    with Store.open(tmp_path / "s.db") as store:
        refs = [_ref(1, "acc1"), _ref(2, "acc1"), _ref(1, "acc2"), _ref(2, "acc2")]
        for ref in refs:
            store.enqueue(ref, START)
        seen: list[MessageRef] = []
        narrowed = Narrowed()
        while page := store.listed(narrowed, 3):
            seen += [row.ref for row in page]
            last = page[-1]
            narrowed = Narrowed(
                before=Position(last.created, last.ref.account_id, last.ref.message_id)
            )

    assert seen == [refs[3], refs[2], refs[1], refs[0]]


def test_the_count_leaves_the_position_out(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        first = store.listed(Narrowed(), 1)[0]
        later = Narrowed(
            before=Position(first.created, first.ref.account_id, first.ref.message_id)
        )
        assert store.matching(Narrowed()) == 7
        assert store.matching(later) == 7
        assert store.matching(Narrowed(keyword="agent-a")) == 3


def test_the_choices_count_messages_by_keyword_and_by_label(tmp_path: Path) -> None:
    """A keyword counts a message once, recorded twice or not carried
    out. A label counts the newest decision of a message alone."""
    with _filled(tmp_path / "s.db") as store:
        _keyword(store, _ref(1), "agent-a", executed=False)

        assert store.keyword_counts() == {"agent-a": 3, "agent-b": 2}
        assert store.label_counts() == {"invoice": 2, "other": 3}


def test_the_list_of_old_keeps_its_order(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        assert _numbers(store.messages(None, 50)) == _numbers(
            store.listed(Narrowed(), 50)
        )


def _at(row: MessageRow) -> Position:
    return Position(row.created, row.ref.account_id, row.ref.message_id)


def _newer(store: Store, narrowed: Narrowed, number: int) -> int | None:
    row = store.message(_ref(number))
    assert row is not None
    found = store.newer(narrowed, _at(row))
    return None if found is None else int(found.ref.message_id[1:])


def test_the_newer_neighbour_is_the_mirror_of_the_next_row(tmp_path: Path) -> None:
    with _filled(tmp_path / "s.db") as store:
        assert _newer(store, Narrowed(), 3) == 4
        assert _newer(store, Narrowed(), 7) is None
        assert _newer(store, Narrowed(state="decided"), 2) == 4
        assert _newer(store, Narrowed(keyword="agent-a"), 1) == 3
        assert _newer(store, Narrowed(no_keyword=True), 4) is None
        assert _newer(store, Narrowed(label="other"), 3) == 4
        assert _newer(store, Narrowed(source="model"), 3) == 7
        # A message the filter no longer holds has neighbours by its place.
        assert _newer(store, Narrowed(label="invoice"), 5) is None
        assert _newer(store, Narrowed(label="invoice"), 6) is None
        assert _newer(store, Narrowed(source="baseline"), 3) == 4


def test_the_newer_neighbour_of_the_same_time_is_split_by_the_ids(
    tmp_path: Path,
) -> None:
    with Store.open(tmp_path / "s.db") as store:
        refs = [_ref(1, "acc1"), _ref(2, "acc1"), _ref(1, "acc2"), _ref(2, "acc2")]
        for ref in refs:
            store.enqueue(ref, START)
        order = [row.ref for row in store.listed(Narrowed(), 10)]
        newer = []
        for ref in order:
            row = store.message(ref)
            assert row is not None
            found = store.newer(Narrowed(), _at(row))
            newer.append(None if found is None else found.ref)

    assert order == [refs[3], refs[2], refs[1], refs[0]]
    assert newer == [None, *order[:-1]]
