"""The plain text of an HTML body, as a reader sees it. Standard library
only.

What a reader would not see is left out: scripts, styles, and elements
hidden by an attribute or by their inline style. Blocks go on lines of
their own, list items get a dash, and a link keeps its address after its
text. An element marked ``aria-hidden`` is left out as well, though a
person sees it: mails mark with it what repeats or decorates, such as
the start of the text once more. What stands in ``<noscript>`` is shown,
since no mail program runs scripts.

An end tag HTML lets a writer leave out is read as a browser reads it:
the body ends an open head, a block an open paragraph, a list item and
a table cell the one before. Every tag costs the same however many are
open, since a stranger chooses how deep a mail is nested.

The mail page of the service shows it, the model of the MCP server and
the agents read it (``mail_text``), so a model reads what a person
sees, no more.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser

# Content of these elements is never shown by a mail client.
_INVISIBLE = {"script", "style", "head", "title", "template"}
_BLOCKS = {
    "p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "table", "blockquote", "pre", "hr", "section", "article", "ul", "ol",
}  # fmt: skip
_VOID = {
    "br", "hr", "img", "meta", "link", "input", "wbr", "col", "area", "base",
    "embed", "source", "track", "param",
}  # fmt: skip
# What may stand in a head. Any other start tag ends it, as a body does.
_OF_THE_HEAD = {
    "base", "basefont", "bgsound", "link", "meta", "title", "noscript",
    "noframes", "style", "script", "template",
}  # fmt: skip
# The start tags that end an open paragraph. Not a table: whether it does
# depends on the document's mode, and what is hidden stays hidden.
_ENDS_A_PARAGRAPH = {
    "address", "article", "aside", "blockquote", "center", "dd", "details",
    "dialog", "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure",
    "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup", "hr",
    "li", "main", "menu", "nav", "ol", "p", "pre", "search", "section",
    "summary", "ul",
}  # fmt: skip
# A browser opens these again after a paragraph or an item it ended, so
# one that hides goes on hiding. Three of a tag are as many as it keeps.
_FORMATTING = {
    "a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small",
    "strike", "strong", "tt", "u",
}  # fmt: skip
_KEPT_OF_A_TAG = 3
# Drawings and formulas have rules of their own for their tags.
_FOREIGN = {
    "svg", "math", "foreignobject", "desc", "title", "mi", "mo", "mn", "ms",
    "mtext", "annotation-xml",
}  # fmt: skip
# What a browser strips from the ends of an address.
_BLANKS = "".join(map(chr, range(33)))
_LENGTH = re.compile(r"^(-?\d*\.?\d+)\s*([a-z%]*)")
# Below these a text cannot be read: in px, and relative to the font.
_SMALLEST_PX = 2.0
_SMALLEST_RELATIVE = 0.2
# A text pushed this far left or up is off any screen.
_FAR_OFF_PX = -500.0
# Only these let ``left`` and ``top`` move an element.
_POSITIONED = {"absolute", "fixed", "relative"}
# Values of a colour that name no colour of their own. Two of them
# alike say nothing about what a reader sees.
_NOT_A_COLOUR = {
    "inherit",
    "initial",
    "unset",
    "revert",
    "revert-layer",
    "currentcolor",
}


def hides(style: str) -> bool:
    """Whether an inline style hides the element's text from a reader:
    not shown, also in Outlook alone (``mso-hide``), too small or too
    faint to see, pushed off the page, cut to nothing, or in the colour
    of its own background. A colour that only matches the page around the
    element, or a style sheet, is not seen here."""
    rules = _declared(style)
    size = _css_length(rules.get("font-size"))
    moved = ("left", "top") if rules.get("position") in _POSITIONED else ()
    indent = [_css_length(rules.get(key)) for key in ("text-indent", *moved)]
    sides = ("height", "max-height", "width", "max-width")
    cut = any(_css_length(rules.get(key)) == (0.0, "px") for key in sides)
    return (
        rules.get("display") == "none"
        or rules.get("mso-hide") == "all"
        or rules.get("visibility") in ("hidden", "collapse")
        or (size is not None and _too_small(*size))
        or _css_number(rules.get("opacity"), default=1.0) < 0.1
        or any(i is not None and i[0] <= _FAR_OFF_PX for i in indent)
        or (cut and rules.get("overflow") == "hidden")
        or rules.get("color") == "transparent"
        or (
            _colour(rules.get("color"))
            and rules["color"] == rules.get("background-color", rules.get("background"))
        )
    )


def _declared(style: str) -> dict[str, str]:
    """The declarations of an inline style by their name, in lower case
    and without comments. The last of a name holds, but one marked
    ``!important`` holds against a later one that is not."""
    rules: dict[str, str] = {}
    marked: set[str] = set()
    for declaration in _uncommented(style).split(";"):
        name, colon, value = declaration.partition(":")
        if not colon:
            continue
        name, value = name.strip().lower(), " ".join(value.lower().split())
        before, bang, word = value.rpartition("!")
        important = bool(bang) and word.strip() == "important"
        if important:
            value = before.rstrip()
            marked.add(name)
        elif name in marked:
            continue
        rules[name] = value
    return rules


def _uncommented(style: str) -> str:
    """A style without its comments. One never closed goes to the end."""
    parts, at = [], 0
    while (start := style.find("/*", at)) >= 0:
        parts.append(style[at:start])
        end = style.find("*/", start + 2)
        if end < 0:
            return " ".join(parts)
        at = end + 2
    return " ".join([*parts, style[at:]])


def _colour(value: str | None) -> bool:
    """Whether a CSS value is a colour of its own: ``#...``, ``rgb(...)``,
    ``hsl(...)`` or a named colour. Not ``inherit`` and the like."""
    if value is None:
        return False
    if value.startswith(("#", "rgb(", "rgba(", "hsl(", "hsla(")):
        return True
    return value.isalpha() and value not in _NOT_A_COLOUR


def _css_length(value: str | None) -> tuple[float, str] | None:
    """A CSS length as number and unit, ``px`` for a bare number."""
    found = _LENGTH.match(value or "")
    if found is None:
        return None
    return float(found.group(1)), found.group(2) or "px"


def _too_small(number: float, unit: str) -> bool:
    if unit in ("px", "pt"):
        return number < _SMALLEST_PX
    if unit in ("em", "rem"):
        return number < _SMALLEST_RELATIVE
    if unit == "%":
        return number < _SMALLEST_RELATIVE * 100
    return number <= 0


def _css_number(value: str | None, default: float) -> float:
    """A CSS number, or a share in per cent as one."""
    if value is None:
        return default
    try:
        if value.endswith("%"):
            return float(value[:-1]) / 100
        return float(value)
    except ValueError:
        return default


@dataclass(frozen=True, slots=True)
class _Kind:
    """Elements whose end tag may be left out: ``tags``, which a later
    start tag ends, but never across one of ``fences``. With ``inside``
    they count only within a fence, as a cell within a table: a browser
    drops the tag elsewhere."""

    tags: frozenset[str]
    fences: frozenset[str]
    inside: bool = False


_TABLE = frozenset({"table", "template", *_FOREIGN})
_KINDS = {
    "head": _Kind(
        frozenset({"head"}), frozenset({"template", "script", "style", *_FOREIGN})
    ),
    "paragraph": _Kind(
        frozenset({"p"}),
        frozenset({
            "applet", "button", "caption", "marquee", "object", "table", "td",
            "template", "th", *_FOREIGN,
        }),
    ),
    # Every element a browser stops at on its way up to the open item.
    "item": _Kind(
        frozenset({"li"}),
        frozenset({
            "applet", "article", "aside", "blockquote", "body", "button",
            "caption", "center", "dd", "details", "dir", "dl", "dt",
            "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2",
            "h3", "h4", "h5", "h6", "header", "hgroup", "iframe", "main",
            "marquee", "menu", "nav", "object", "ol", "pre", "search",
            "section", "select", "summary", "table", "tbody", "td",
            "template", "textarea", "tfoot", "th", "thead", "tr", "ul",
            *_FOREIGN,
        }),
    ),
    "row": _Kind(frozenset({"tr"}), _TABLE, inside=True),
    "cell": _Kind(frozenset({"td", "th"}), _TABLE, inside=True),
}  # fmt: skip
# The kinds a tag has a part in, so any other tag asks none.
_KINDS_OF = {
    tag: [name for name, kind in _KINDS.items() if tag in kind.tags | kind.fences]
    for kind in _KINDS.values()
    for tag in kind.tags | kind.fences
}
# What a start tag ends, in this order.
_ENDS = {
    **{tag: ("paragraph",) for tag in _ENDS_A_PARAGRAPH},
    "li": ("item", "paragraph"),
    "tr": ("cell", "row"),
    "td": ("cell",),
    "th": ("cell",),
}


@dataclass(slots=True)
class _Open:
    """An element not closed yet, with the kinds it has a part in."""

    tag: str
    hidden: bool
    kinds: list[str]


@dataclass(slots=True)
class _Link:
    """The link whose text is read now: its element's place among the
    open ones, its address, and where its text starts in the parts."""

    depth: int
    address: str
    start: int


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._open: list[_Open] = []
        self._tags: Counter[str] = Counter()
        # How many of the open elements hide what is in them.
        self._hiding = 0
        # Per kind the places of its open elements, None for a fence.
        self._places: dict[str, list[int | None]] = {name: [] for name in _KINDS}
        self._link: _Link | None = None
        self._in_body = False

    @property
    def hidden(self) -> bool:
        return self._hiding > 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Of an attribute written twice a browser takes the first.
        values = dict(reversed(attrs))
        if tag == "head" and self._in_body:
            return  # A browser drops a head once the body has begun.
        if tag not in _OF_THE_HEAD and tag not in ("html", "head"):
            self._begin_body()
        for kind in _ENDS.get(tag, ()):
            self._end_open(kind)
        if tag == "a":
            # A link does not stand in a link: the next one ends it.
            self.end_link()
        if not self.hidden:
            if tag in _BLOCKS:
                self.parts.append("\n")
            if tag == "li":
                self.parts.append("- ")
        if tag not in _VOID:
            self._push(tag, values)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """``<div/>`` opens a ``div`` in HTML: the slash says nothing."""
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        """Closes the innermost open element of that name, and what it left
        open inside. An end tag without its start tag closes nothing, so it
        cannot end a hidden element early."""
        if not self._tags[tag]:
            return
        at = len(self._open) - 1
        while self._open[at].tag != tag:
            at -= 1
        self._close(at)

    def handle_data(self, data: str) -> None:
        if (not self._open or self._open[-1].tag in ("html", "head")) and data.strip():
            self._begin_body()
        if not self.hidden:
            self.parts.append(data)

    def end_link(self) -> None:
        """The address after the text of the link read now, unless it is
        that text."""
        link, self._link = self._link, None
        if link is None:
            return
        label = "".join(self.parts[link.start :]).strip()
        if link.address != label:
            self.parts.append(f" ({link.address})")

    def _push(self, tag: str, values: dict[str, str | None]) -> None:
        hides_it = (
            tag in _INVISIBLE
            or "hidden" in values
            or values.get("aria-hidden") == "true"
            or hides(values.get("style") or "")
        )
        depth = len(self._open)
        self._add(tag, hides_it)
        if (
            tag == "a"
            and not self.hidden
            and (address := _leads_to(values.get("href")))
        ):
            self._link = _Link(depth, address, len(self.parts))

    def _add(self, tag: str, hides_it: bool) -> None:
        depth, kinds = len(self._open), []
        for name in _KINDS_OF.get(tag, ()):
            places, member = self._places[name], tag in _KINDS[name].tags
            if member and _KINDS[name].inside and not places:
                continue
            places.append(depth if member else None)
            kinds.append(name)
        self._open.append(_Open(tag, hides_it, kinds))
        self._tags[tag] += 1
        self._hiding += hides_it

    def _begin_body(self) -> None:
        self._in_body = True
        self._end_open("head")

    def _end_open(self, kind: str) -> None:
        """Closes the open element of the kind, if a start tag may."""
        places = self._places[kind]
        if not places or (at := places[-1]) is None:
            return
        again: Counter[str] = Counter()
        if self._hiding and kind in ("paragraph", "item"):
            for element in self._open[at:]:
                if element.hidden and element.tag in _FORMATTING:
                    again[element.tag] += 1
        self._close(at)
        for tag, times in again.items():
            for _ in range(min(times, _KEPT_OF_A_TAG)):
                self._add(tag, True)

    def _close(self, at: int) -> None:
        """Closes the open elements from the place ``at`` on."""
        if self._link is not None and self._link.depth >= at:
            self.end_link()
        tag, hiding = self._open[at].tag, self._hiding
        while len(self._open) > at:
            element = self._open.pop()
            self._tags[element.tag] -= 1
            self._hiding -= element.hidden
            for name in element.kinds:
                self._places[name].pop()
        if not hiding and tag in _BLOCKS:
            self.parts.append("\n")


def _leads_to(href: str | None) -> str | None:
    """Where a link leads on the web, as a browser reads ``href``: without
    white space around it and line breaks in it, the scheme in any case or
    left out. None for any other link."""
    if href is None:
        return None
    address = re.sub(r"[\t\r\n]", "", href).strip(_BLANKS)
    on_the_web = address.lower().startswith(("http://", "https://", "//"))
    return address if on_the_web else None


def from_html(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    parser.end_link()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def mail_text(text: str | None, html: str | None) -> str:
    """The text of a mail as a reader sees it: its text part as it is,
    when that holds more than white space, else the visible text of its
    HTML part, else nothing. A text part of white space only stands
    beside the HTML in some mails and hides nothing."""
    if text and text.strip():
        return text
    if html:
        return from_html(html)
    return ""
