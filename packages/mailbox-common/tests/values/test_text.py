"""Text on one line, for a reader and for the wire, and counted in words."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from benethos_mailbox_common.values import text
from benethos_mailbox_common.values.text import (
    control_in,
    ends_line,
    escaped,
    has_control,
    joined,
    plural,
)

# Every character ``str.splitlines`` breaks on, and the other controls.
READER_BREAKS = ["\n", "\r", "\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029"]
CONTROLS = ["\x00", "\x01", "\x1b", "\x7f", "\t"]


@pytest.mark.parametrize("value", READER_BREAKS + CONTROLS)
def test_a_reader_sees_every_break_and_control(value: str) -> None:
    text = f"a{value}b"
    assert len(escaped(text).splitlines()) == 1 and value not in escaped(text)
    assert joined(text) == "a b"


# The controls of C1, which ``joined`` leaves in the text.
C1 = ["\x80", "\x94", "\x9b", "\x9f"]
# A lone surrogate, which a JSON body can carry and no encoding writes.
SURROGATES = ["\ud800", "\udc00", "\udfff"]


@pytest.mark.parametrize("value", READER_BREAKS + CONTROLS + C1 + SURROGATES)
def test_a_name_holds_no_control_character_of_either_block(value: str) -> None:
    assert has_control(f"a{value}b")


# What nobody sees: the space and the joiner of no width, the byte order
# mark, the soft hyphen, and the tags at both ends of their block.
UNSEEN = ["\u200b", "\u2060", "\ufeff", "\u00ad", "\U000e0000", "\U000e007f"]
# The invisible marks of Mongolian, mathematics, old digit shapes,
# annotations, hieroglyphs, shorthand and music.
UNSEEN += [
    chr(code)
    for first, last in (
        (0x180E, 0x180E),
        (0x2061, 0x2064),
        (0x206A, 0x206F),
        (0xFFF9, 0xFFFB),
        (0x13430, 0x1343F),
        (0x1BCA0, 0x1BCA3),
        (0x1D173, 0x1D17A),
    )
    for code in range(first, last + 1)
]


@pytest.mark.parametrize("value", UNSEEN)
def test_a_name_holds_nothing_nobody_sees(value: str) -> None:
    assert has_control(f"a{value}b")


@pytest.mark.parametrize(
    "value",
    [
        "\u200c",
        "\u200d",
        "\ufe0e",
        "\ufe0f",
        "\U000e0100",
        # A family, joined, and a heart in colour.
        "\U0001f468\u200d\U0001f469\u200d\U0001f467",
        "\u2764\ufe0f",
        # Format characters a reader sees: signs of Arabic, Syriac, Kaithi.
        *"\u0600\u0605\u06dd\u070f\u0890\u08e2\U000110bd",
        # The fillers of Hangul, letters of their script.
        *"\u115f\u1160\u3164\uffa0",
    ],
)
def test_a_name_may_hold_what_an_emoji_and_a_script_need(value: str) -> None:
    assert not has_control(f"a{value}b")


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ("soft\u00adhyphen\u200b", "U+00AD at character 5"),
        ("\U000e0067flag", "U+E0067 at character 1"),
        ("line\n", "U+000A at character 5"),
        ("\ud800", "U+D800 at character 1"),
        ("Zoë", None),
    ],
)
def test_the_first_character_nobody_sees_is_named(value: str, said: str | None) -> None:
    assert control_in(value) == said


@pytest.mark.parametrize("value", ["a b", "é", "ümlaut", "\xa0", "名前"])
def test_a_name_may_hold_spaces_and_letters_beyond_ascii(value: str) -> None:
    assert not has_control(value)


def test_escaped_writes_the_break_as_its_escape() -> None:
    assert escaped("evil\nINFO forged") == "evil\\nINFO forged"
    assert escaped("plain text, with ümlauts") == "plain text, with ümlauts"


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("\x9b", "\\x9b"),
        ("\x85", "\\x85"),
        ("\u202e", "\\u202e"),
        ("\u2066", "\\u2066"),
        ("\u061c", "\\u061c"),
        ("\ud800", "\\ud800"),
    ],
)
def test_escaped_writes_c1_direction_and_a_lone_surrogate_as_escapes(
    value: str, written: str
) -> None:
    assert escaped(f"a{value}b") == f"a{written}b"


# The marks that turn the direction of the text after them.
_DIRECTION = frozenset(
    map(chr, (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)))
)


def test_escaped_writes_exactly_the_controls_separators_marks_and_surrogates() -> None:
    """The rule by Unicode's own categories: control, line and paragraph
    separator, surrogate, and the marks of direction. Checked over every
    code point."""
    for code in range(0x110000):
        char = chr(code)
        unsafe = (
            unicodedata.category(char) in {"Cc", "Zl", "Zp", "Cs"} or char in _DIRECTION
        )
        assert (escaped(char) != char) is unsafe, hex(code)


def test_the_module_writes_every_character_it_escapes_as_an_escape() -> None:
    """A reader sees what the rule holds, and no editor drops a mark of
    direction from it unseen."""
    assert Path(text.__file__).read_bytes().isascii()


def test_joined_makes_one_space_of_a_run() -> None:
    assert joined("Re:\r\n  next") == "Re:   next"
    assert joined("one\n\n\ntwo") == "one two"


@pytest.mark.parametrize("value", ["\r", "\n", "\x00"])
def test_the_wire_ends_a_line_at_cr_lf_and_nul(value: str) -> None:
    assert ends_line("fine", f"a{value}b")


@pytest.mark.parametrize("value", ["\x85", "\u2028", "\t", "\x01", '"'])
def test_the_wire_carries_the_rest_as_data(value: str) -> None:
    assert not ends_line(f"a{value}b")


def test_plural() -> None:
    assert plural(0, "record") == "0 records"
    assert plural(1, "record") == "1 record"
    assert plural(2, "record") == "2 records"
