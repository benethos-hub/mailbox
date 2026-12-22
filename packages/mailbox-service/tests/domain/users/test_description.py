"""The rule of a user's description: one line, trimmed, at most
``MAX_DESCRIPTION`` characters, an empty text none. A refusal names the
rule and never repeats the text."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.domain.users import MAX_DESCRIPTION, described
from benethos_mailbox_service.errors import BadRequestError


def test_a_description_is_kept_without_the_spaces_around_it() -> None:
    assert described("  Reads the night shift's mail \t") == (
        "Reads the night shift's mail"
    )


@pytest.mark.parametrize("empty", ["", "   ", "\t"])
def test_an_empty_text_is_none(empty: str) -> None:
    assert described(empty) is None


def test_the_length_is_counted_after_the_trim() -> None:
    longest = "x" * MAX_DESCRIPTION
    assert described(f"  {longest}  ") == longest


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("y" * (MAX_DESCRIPTION + 1), f"has {MAX_DESCRIPTION} characters at most"),
        ("first line\nsecond line", "must not hold a line break"),
        ("a bell\x07rings", "control character"),
        ("a C1\x85char", "control character"),
    ],
)
def test_a_description_that_breaks_a_rule_is_refused(text: str, rule: str) -> None:
    with pytest.raises(BadRequestError) as refused:
        described(text)
    assert rule in refused.value.message
    assert text.strip()[:10] not in refused.value.message
