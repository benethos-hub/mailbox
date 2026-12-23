"""What the inline style of an element does to its text, for the text of
an HTML mail. Standard library only.

A style hides in one of two ways. ``display:none`` and its like take the
element away with all that is in it, and nothing inside brings it back
(``Look.gone``). The size and the colour of the font, ``visibility`` and
the indent of a line pass from an element to those inside it, and each of
them may set its own: a column of ``font-size:0`` holding text of
``font-size:13px`` is how many newsletters close the gap between columns
(``Seen``).

A declaration is read as a browser reads it: comments, quotes and
escapes, the last of a name holds, and one that cannot be read counts as
not written. Style sheets are not read.
"""

from __future__ import annotations

import re
import string
from collections.abc import Callable
from dataclasses import dataclass, replace

from . import colours

# The font of a mail that names none, in px.
_USUAL_PX = 16.0
# Below these a text cannot be read: in the unit it is written in, and
# relative to the font around it.
_SMALLEST_PX = 2.0
_SMALLEST_RELATIVE = 0.2
# A text pushed this far left or up is off any screen.
_FAR_OFF_PX = -500.0
# Only these let ``left`` and ``top`` move an element.
_POSITIONED = {"absolute", "fixed", "relative"}

_LARGEST = 1e6
_LENGTH = re.compile(
    r"([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d{1,3})?)([a-z]*|%)", re.ASCII
)
# The units of a length in px, those of the window for a window of 600 px.
_IN_PX = {
    "": 1.0, "px": 1.0, "pt": 4 / 3, "pc": 16.0, "in": 96.0, "cm": 37.8,
    "mm": 3.78, "q": 0.945, "vw": 6.0, "vh": 6.0, "vmin": 6.0, "vmax": 6.0,
}  # fmt: skip
# Those relative to a font, as a share of it.
_OF_THE_FONT = {"em": 1.0, "%": 0.01, "ex": 0.5, "ch": 0.5}
_SIZES = {
    "xx-small": 9.0, "x-small": 10.0, "small": 13.0, "medium": 16.0,
    "large": 18.0, "x-large": 24.0, "xx-large": 32.0, "xxx-large": 48.0,
    "initial": 16.0,
}  # fmt: skip
_RELATIVE_SIZES = {"smaller": 5 / 6, "larger": 6 / 5}

_ANYWHERE = colours.AROUND
_FROM_AROUND = _ANYWHERE - {"initial"}
_DISPLAYS = _ANYWHERE | {
    "none", "block", "inline", "inline-block", "contents", "flow-root",
    "list-item", "run-in", "flex", "inline-flex", "grid", "inline-grid",
    "ruby", "table", "inline-table", "table-row", "table-cell",
    "table-column", "table-caption", "table-row-group", "table-header-group",
    "table-footer-group", "table-column-group", "-webkit-box",
    "-webkit-inline-box", "-webkit-flex", "-webkit-inline-flex",
}  # fmt: skip
_TWO_DISPLAYS = re.compile(
    r"(?:block|inline) (?:flow|flow-root|table|flex|grid|ruby)", re.ASCII
)
# The displays a line within which has an indent of its own.
_WITH_LINES = {
    "block", "inline-block", "flow-root", "list-item", "table-cell",
    "table-caption",
}  # fmt: skip
_OVERFLOWS = _ANYWHERE | {"visible", "hidden", "clip", "scroll", "auto", "overlay"}
_SHOWS_WITHIN = {"hidden", "scroll", "auto", "overlay"}
_BOX_SIZES = _ANYWHERE | {
    "auto", "none", "min-content", "max-content", "fit-content",
}  # fmt: skip
_KEYWORDS: dict[str, frozenset[str]] = {
    "visibility": _ANYWHERE | {"visible", "hidden", "collapse"},
    "position": _ANYWHERE
    | {"static", "relative", "absolute", "fixed", "sticky", "-webkit-sticky"},
    "overflow-x": _OVERFLOWS,
    "overflow-y": _OVERFLOWS,
}
_BEFORE_THE_SIZE = re.compile(
    r"normal|italic|oblique|small-caps|bold(?:er)?|lighter|[1-9]\d\d"
    r"|(?:ultra-|extra-|semi-)?(?:condensed|expanded)",
    re.ASCII,
)
# A browser lowers these letters alone: other alphabets have signs that
# would turn into one of them, such as the Kelvin sign into a k.
_IN_LOWER_CASE = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
_FONTS_OF_THE_SYSTEM = {
    "caption", "icon", "menu", "message-box", "small-caption", "status-bar",
}  # fmt: skip

# What an attribute names whose value is not read.
READABLE = (16.0, "px")
SOME_COLOUR = "a colour"
SOME_GROUND = colours.UNKNOWN


@dataclass(frozen=True, slots=True)
class Look:
    """What one element says of its own text. None stands for what it
    leaves to the element around it."""

    # Not there, with all that is in it.
    gone: bool = False
    # A size of the font as a number and its unit, "px" once absolute.
    size: tuple[float, str] | None = None
    visible: bool | None = None
    colour: str | None = None
    # What it paints behind its text: a colour, or something not known.
    ground: str | None = None
    # Whether its first line starts far off the page.
    far_off: bool | None = None

    @property
    def passes_on(self) -> bool:
        """Whether it says anything the elements inside it take over."""
        return self != Look(gone=self.gone)


@dataclass(frozen=True, slots=True)
class Seen:
    """How the text at one place is shown, by all the elements around it
    that are there."""

    size: float = _USUAL_PX
    # The size ``rem`` counts by: that of the element ``html``.
    root: float = _USUAL_PX
    visible: bool = True
    colour: str | None = None
    # The background of the text, known only since an element painted it
    # in the colour of its own text.
    ground: str | None = None
    far_off: bool = False

    @property
    def hidden(self) -> bool:
        return (
            self.size < _SMALLEST_PX
            or not self.visible
            or self.colour == colours.CLEAR
            or (self.ground is not None and self.colour == self.ground)
            or self.far_off
        )

    def inside(self, look: Look) -> Seen:
        """The same inside an element of that look."""
        return replace(
            self,
            size=self.size if look.size is None else self._sized(*look.size),
            visible=self.visible if look.visible is None else look.visible,
            colour=look.colour or self.colour,
            ground=self._ground_of(look),
            far_off=self.far_off if look.far_off is None else look.far_off,
        )

    def _sized(self, number: float, unit: str) -> float:
        if unit == "px":
            return number
        return number * (self.root if unit == "rem" else self.size)

    def _ground_of(self, look: Look) -> str | None:
        if look.ground is None:
            return self.ground
        colour = look.colour or (self.colour if self.ground else None)
        return look.ground if look.ground == colour else None


def look_of(style: str, lines: bool = True) -> Look:
    """What an inline style says. ``lines``: whether the element is a
    block of lines unless its style says otherwise, since an indent does
    nothing to any other."""
    if not style.strip():
        return Look()
    rules = _declared(style)
    display = rules.get("display")
    if display is not None and display not in _ANYWHERE:
        lines = display in _WITH_LINES or display.startswith("block ")
    visibility = _own_value(rules, "visibility")
    colour, ground = _own_value(rules, "color"), _own_value(rules, "background-color")
    if rules.get("background-color") == "currentcolor":
        ground = colour
    return Look(
        gone=(
            display == "none"
            or _css_number(rules.get("opacity", "1")) < 0.1
            or _pushed_away(rules)
            or _cut_to_nothing(rules)
        ),
        size=_font_size(_own_value(rules, "font-size")),
        visible=None if visibility is None else visibility in ("visible", "initial"),
        colour="canvastext" if colour == "initial" else colour,
        ground=None if ground in (colours.CLEAR, "initial") else ground,
        far_off=_indented(rules, lines),
    )


def _own_value(rules: dict[str, str], name: str) -> str | None:
    """A value of the element's own, None where it takes the one around."""
    value = rules.get(name)
    return None if value in _FROM_AROUND or value == "currentcolor" else value


def _indented(rules: dict[str, str], lines: bool) -> bool | None:
    """Whether the first line starts far off. An indent on what is no
    block of lines counts where it hides: what stands in it may be one."""
    indent = _in_px(_own_value(rules, "text-indent"))
    if indent is None:
        return None
    far = indent <= _FAR_OFF_PX
    return far if far or lines else None


def _pushed_away(rules: dict[str, str]) -> bool:
    if rules.get("position") not in _POSITIONED:
        return False
    sides = (_in_px(rules.get(side)) for side in ("left", "top"))
    return any(side is not None and side <= _FAR_OFF_PX for side in sides)


def _cut_to_nothing(rules: dict[str, str]) -> bool:
    """Whether the box has no height or no width and shows nothing beyond
    it. Of two axes one that is cut never leaves the other ``visible``."""
    along = [rules.get("overflow-x"), rules.get("overflow-y")]
    both = not _SHOWS_WITHIN.isdisjoint(along)
    return any(
        (both or overflow == "clip")
        and 0 in (_in_px(rules.get(side)), _in_px(rules.get(f"max-{side}")))
        for overflow, side in zip(along, ("width", "height"), strict=True)
    )


def _declared(style: str) -> dict[str, str]:
    """The declarations read here, by their name. The last of a name that
    can be read holds, but one marked ``!important`` holds against a later
    one that is not."""
    rules: dict[str, str] = {}
    marked: set[str] = set()
    for name, value in _declarations(style):
        before, bang, word = value.rpartition("!")
        important = bool(bang) and word.strip() == "important"
        if important:
            value = before.rstrip()
        for own_name, own_value in _taken_apart(name, value):
            readable = _READERS.get(own_name)
            if readable is None or not readable(own_value):
                continue
            if important:
                marked.add(own_name)
            elif own_name in marked:
                continue
            rules[own_name] = own_value
    return rules


def _taken_apart(name: str, value: str) -> list[tuple[str, str]]:
    """A declaration under the names it is read by here: ``overflow``
    stands for two, and of a background the colour alone is told."""
    if name == "overflow":
        x, _, y = value.partition(" ")
        both = [("overflow-x", x), ("overflow-y", y or x)]
        return both if all(v in _OVERFLOWS for _, v in both) else []
    if name in ("color", "background-color"):
        return [(name, colours.colour(value))]
    if name == "font":
        return [("font-size", _size_of_font(value))]
    if name == "background":
        return [("background-color", colours.ground(value))]
    return [(name, value)]


def _size_of_font(value: str) -> str:
    """The size ``font`` names among the rest, ``""`` where it cannot be
    read. A font of the system has one that can be."""
    if value in _ANYWHERE:
        return value
    if value in _FONTS_OF_THE_SYSTEM:
        return "medium"
    words = value.split()
    for word in words[:-1]:
        if not _BEFORE_THE_SIZE.fullmatch(word):
            return word.partition("/")[0]
    return ""


def _declarations(style: str) -> list[tuple[str, str]]:
    """Each name with its value as a browser takes a style apart: in lower
    case, without comments, escapes read, and no ``;`` within quotes or
    brackets ends one."""
    found: list[tuple[str, str]] = []
    name: str | None = None
    parts: list[str] = []
    depth = 0

    def text() -> str:
        return " ".join("".join(parts).translate(_IN_LOWER_CASE).split())

    for piece in _PIECES.finditer(style):
        token = piece.group()
        if token.startswith("/*"):
            parts.append(" ")
        elif token.startswith("\\"):
            parts.append(_escaped(token))
        elif token == ":" and name is None and not depth:
            name = text()
            parts.clear()
        elif token == ";" and not depth:
            if name is not None:
                found.append((name, text()))
            name = None
            parts.clear()
        else:
            depth = max(0, depth + (token in "([{") - (token in ")]}"))
            parts.append(token)
    if name is not None:
        found.append((name, text()))
    return found


# A comment or a string never closed goes to the end.
_PIECES = re.compile(
    r"/\*(?:[^*]|\*(?!/))*(?:\*/)?"
    r"|\\[0-9a-fA-F]{1,6}\s?|\\."
    r'|"(?:[^"\\]|\\.)*"?|\'(?:[^\'\\]|\\.)*\'?'
    r"|[^\\\"'/:;()\[\]{}]+|.",
    re.DOTALL,
)


def _escaped(token: str) -> str:
    """The character an escape stands for: ``\\6e`` or ``\\n`` for n."""
    digits = token[1:].strip()
    if not re.fullmatch(r"[0-9a-fA-F]+", digits):
        return token[1:]
    code = int(digits, 16)
    return chr(code) if 0 < code < 0xD800 or 0xE000 <= code < 0x110000 else "\ufffd"


def _css_length(value: str) -> tuple[float, str] | None:
    """A length as its number and its unit, None for what is none."""
    found = _LENGTH.fullmatch(value)
    if found is None:
        return None
    unit = found.group(2)
    if unit not in _IN_PX and unit not in _OF_THE_FONT and unit != "rem":
        return None
    # Nothing is larger, so that no product of two becomes no number.
    return max(-_LARGEST, min(_LARGEST, float(found.group(1)))), unit


def _in_px(value: str | None) -> float | None:
    """A length in px, a relative one in a font of the usual size. A
    share of the box stays the number it is."""
    found = _css_length(value or "")
    if found is None:
        return None
    number, unit = found
    if unit in _OF_THE_FONT and unit != "%":
        return number * _OF_THE_FONT[unit] * _USUAL_PX
    return number * _IN_PX.get(unit, _USUAL_PX if unit == "rem" else 1.0)


def _font_size(value: str | None) -> tuple[float, str] | None:
    """The size of a font for ``Look.size``, 0 for one nobody can read."""
    if value is None:
        return None
    if value in _SIZES:
        return _SIZES[value], "px"
    if value in _RELATIVE_SIZES:
        return _RELATIVE_SIZES[value], "em"
    found = _css_length(value)
    if found is None:
        return None
    number, unit = found
    if unit in _IN_PX:
        # In pt as in px: 1.9pt is no more readable than 1.9px.
        unread = unit in ("", "px", "pt") and number < _SMALLEST_PX
        return 0.0 if unread else number * _IN_PX[unit], "px"
    share = number * _OF_THE_FONT.get(unit, 1.0)
    if share < _SMALLEST_RELATIVE:
        return 0.0, "px"
    return share, "rem" if unit == "rem" else "em"


def _css_number(value: str) -> float:
    """A number, or a share in per cent as one, 1 for a word."""
    found = _LENGTH.fullmatch(value)
    if found is None or found.group(2) not in ("", "%"):
        return 1.0
    return float(found.group(1)) * (0.01 if found.group(2) else 1.0)


def _reads_font_size(value: str) -> bool:
    if value in _SIZES or value in _RELATIVE_SIZES or value in _ANYWHERE:
        return True
    found = _css_length(value)
    if found is None or found[0] < 0:
        return False
    # Some mail programs read a bare number as px, the others not at all.
    # It counts where it hides.
    return found[1] != "" or found[0] < _SMALLEST_PX


def _reads_place(value: str) -> bool:
    found = _css_length(value)
    if found is None:
        return value in _ANYWHERE or value == "auto"
    return found[1] != "" or found[0] == 0 or found[0] <= _FAR_OFF_PX


def _reads_box_size(value: str) -> bool:
    found = _css_length(value)
    if found is None:
        return value in _BOX_SIZES
    return found[0] == 0 or (found[0] > 0 and found[1] != "")


def _reads_opacity(value: str) -> bool:
    found = _LENGTH.fullmatch(value)
    return value in _ANYWHERE or (found is not None and found.group(2) in ("", "%"))


def _reads_display(value: str) -> bool:
    return value in _DISPLAYS or _TWO_DISPLAYS.fullmatch(value) is not None


# The properties read here, each with whether a value can be read.
_READERS: dict[str, Callable[[str], bool]] = {
    "display": _reads_display,
    "font-size": _reads_font_size,
    "opacity": _reads_opacity,
    "color": bool,
    "background-color": bool,
    **dict.fromkeys(("text-indent", "left", "top"), _reads_place),
    **dict.fromkeys(("height", "max-height", "width", "max-width"), _reads_box_size),
    **{name: words.__contains__ for name, words in _KEYWORDS.items()},
}
