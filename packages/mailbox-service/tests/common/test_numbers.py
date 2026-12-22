"""Whole numbers out of a text somebody else wrote."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.common.numbers import whole


@pytest.mark.parametrize(
    "value",
    [None, "", "-1", "+1", "1.5", "1e3", " 1", "1\n", "\u00b2", "\u2460", "\u0663"],
)
def test_what_is_no_whole_number(value: str | None) -> None:
    assert whole(value) is None


def test_a_number_of_too_many_digits_is_none() -> None:
    assert whole("9" * 20) == int("9" * 20)
    assert whole("9" * 21) is None
    assert whole("9" * 5000) is None
    assert whole("0993", digits=5) == 993
