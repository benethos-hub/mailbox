"""A grant as a row of the editor and back: what a save does not touch comes
back as it was, and nothing typed is dropped."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from starlette.datastructures import FormData

from benethos_mailbox_service.data.models import Grant, Role
from benethos_mailbox_service.web.pages.grants import (
    GrantFormError,
    GrantRow,
    read_grants,
    rows_of,
    typed_rows,
    with_role,
)

BERLIN = ZoneInfo("Europe/Berlin")
FULL = Grant(
    accounts=["acc_1"],
    allow=["send", "get_message"],
    recipients=["anna@example.org", "*@example.com"],
    max_sends_per_day=5,
    folders=["inbox", "A name"],
    expires_at=datetime(2027, 10, 31, 1, 30, 45, tzinfo=UTC),
)


def _sent(row: GrantRow, index: int = 0) -> FormData:
    """The form as the page shows ``row``, sent untouched."""
    at = f"g{index}_"
    return FormData(
        [
            ("grants", str(index + 1)),
            *((at + "accounts", account) for account in row.accounts),
            *((at + "allow", group) for group in row.groups),
            (at + "more", row.more),
            (at + "max", row.max_per_day),
            (at + "expires", row.expires),
            (at + "ends", row.ends),
            *((at + "recipients", one) for one in row.recipients.splitlines()),
            *((at + "folders", one) for one in row.folders.splitlines()),
        ]
    )


def test_a_grant_shown_and_saved_is_the_same() -> None:
    """Its end is in the hour the zone passes twice, and holds seconds."""
    row, _ = rows_of([FULL], BERLIN)
    assert row.expires == "2027-10-31T02:30"
    assert read_grants(_sent(row), BERLIN) == [FULL]


@pytest.mark.parametrize("ends", ["", "soon", "2027-10-31T01:30:45"])
def test_an_end_typed_is_read_in_the_zone(ends: str) -> None:
    row = GrantRow(["acc_1"], ["send"], "", "", "", expires="2027-06-01T12:00")
    form = FormData([*_sent(row).multi_items(), ("g0_ends", ends)])
    [grant] = read_grants(form, BERLIN)
    assert grant.expires_at == datetime(2027, 6, 1, 10, 0, tzinfo=UTC)


def test_an_end_changed_is_the_one_typed() -> None:
    row, _ = rows_of([FULL], BERLIN)
    pairs = [p for p in _sent(row).multi_items() if p[0] != "g0_expires"]
    [grant] = read_grants(FormData([*pairs, ("g0_expires", "")]), BERLIN)
    assert grant.expires_at is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("recipients", "anna@example.org"),
        ("max", "3"),
        ("expires", "2027-06-01T12:00"),
        ("folders", "inbox"),
    ],
)
def test_limits_alone_are_refused_and_shown_again(field: str, value: str) -> None:
    form = FormData([("grants", "1"), (f"g0_{field}", value)])
    with pytest.raises(GrantFormError, match="holds limits alone") as refused:
        read_grants(form, UTC)
    assert refused.value.field == "g0_accounts"
    assert len(typed_rows(form)) == 2


def test_an_empty_row_is_none() -> None:
    form = FormData([("grants", "2"), ("g0_max", " "), ("g1_recipients", "")])
    assert read_grants(form, UTC) == []


def test_a_role_loaded_brings_every_limit_of_its_grants() -> None:
    """Each field of a grant but its accounts and its end, so one added
    later is not forgotten here."""
    left_out = {"accounts", "expires_at"}
    form = with_role(FormData([]), Role(id="reader", grants=[FULL]))
    pairs = [*form.multi_items(), ("g0_accounts", "acc_2")]
    [grant] = read_grants(FormData(pairs), UTC)
    assert set(Grant.model_fields) - left_out == {
        name
        for name in Grant.model_fields
        if name not in left_out and getattr(FULL, name) is not None
    }
    for name in set(Grant.model_fields) - left_out:
        assert getattr(grant, name) == getattr(FULL, name), name
