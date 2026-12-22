"""The plain text of an HTML body, as a reader sees it. Standard library
only.

What a reader would not see is left out: scripts, styles, and elements
hidden by an attribute or by their inline style. Blocks go on lines of
their own, list items get a dash, and a link keeps its address after its
text. An element marked ``aria-hidden`` is left out as well, though a
person sees it: mails mark with it what repeats or decorates, such as
the start of the text once more. What stands in ``<noscript>`` is shown,
since no mail program runs scripts.

Tags are read as a browser reads them, also those of a mail that closes
them in the wrong order or not at all. The body ends an open head, a
block an open paragraph, a list item and a table cell the one before. An
end tag closes its element only where a browser does, so an element that
hides goes on hiding until then: ``</span>`` closes no block inside the
``span``, ``</b>`` lets a block inside it stay open. Every tag costs the
same however many are open, since a stranger chooses how deep a mail is
nested.

The mail page of the service shows it, the model of the MCP server and
the agents read it (``mail_text``), so a model reads what a person
sees, no more.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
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
# A browser opens these again after an element that closed around them,
# so one that hides goes on hiding. Three of a tag are as many as it
# keeps.
_FORMATTING = frozenset({
    "a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small",
    "strike", "strong", "tt", "u",
})  # fmt: skip
_KEPT_OF_A_TAG = 3
# But not one within these, which end with what they hold.
_ENDS_ITS_FORMATTING = frozenset(
    {"applet", "caption", "marquee", "object", "td", "template", "th"}
)
# Drawings and formulas have rules of their own for their tags: a start
# tag within one ends nothing around it. These parts of them stop the
# search of an end tag as well.
_FOREIGN = {
    "annotation-xml", "desc", "foreignobject", "mi", "mn", "mo", "ms",
    "mtext", "title",
}  # fmt: skip
# Parts of a table. A browser drops their tags anywhere else.
_OF_A_TABLE = frozenset({
    "caption", "col", "colgroup", "tbody", "td", "tfoot", "th", "thead", "tr",
})  # fmt: skip
# The elements an end tag closes with whatever they left open inside, as
# long as nothing of ``scope`` stands between.
_CLOSED_IN_SCOPE = frozenset({
    "address", "applet", "article", "aside", "blockquote", "button", "center",
    "dd", "details", "dialog", "dir", "div", "dl", "dt", "fieldset",
    "figcaption", "figure", "footer", "form", "header", "hgroup", "listing",
    "main", "marquee", "menu", "nav", "object", "ol", "pre", "search",
    "section", "summary", "ul",
})  # fmt: skip
_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_SCOPE = {
    "applet", "caption", "marquee", "object", "table", "td", "template", "th",
    *_FOREIGN,
}  # fmt: skip
# Every element HTML treats in a way of its own. An end tag of another
# one, such as ``span``, closes nothing across them.
_SPECIAL = {
    *_CLOSED_IN_SCOPE, *_HEADINGS, *_OF_A_TABLE, *_SCOPE, "body", "head",
    "html", "iframe", "li", "noembed", "noframes", "noscript", "p",
    "plaintext", "script", "select", "style", "textarea", "xmp",
}  # fmt: skip
_DRAWN = {"math", "svg"}
# Where the search for an open element ends, by what is searched: for an
# end tag, and for what a start tag ends.
_FENCES = {
    "scope": _SCOPE,
    "paragraph": {*_SCOPE, "button"},
    "item": {*_SCOPE, "ol", "ul"},
    "table": {"table", "template"},
    "special": _SPECIAL,
    "new block": {*_SCOPE, *_DRAWN, "button"},
    # A browser looks through these alone for the item before.
    "new item": {*_SPECIAL, *_DRAWN} - {"address", "div", "li", "p"},
    "new cell": {*_DRAWN, *_FOREIGN, "table", "template"},
    # The body ends an open head, but not from within these.
    "head": {*_DRAWN, "script", "style", "template", "title"},
}
_FENCES_OF = {
    tag: [name for name, tags in _FENCES.items() if tag in tags]
    for tag in set().union(*_FENCES.values())
}
# What a start tag ends: elements, and where the search for them ends.
_ENDS: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {
    **{tag: ((("p",), "new block"),) for tag in _ENDS_A_PARAGRAPH},
    "li": ((("li",), "new item"), (("p",), "new block")),
    "tr": ((("td", "th"), "new cell"), (("tr",), "new cell")),
    "td": ((("td", "th"), "new cell"),),
    "th": ((("td", "th"), "new cell"),),
}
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


@dataclass(slots=True)
class _Open:
    """An element not closed yet."""

    tag: str
    hidden: bool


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
        # Where the open elements of each tag stand among them, and those
        # each search ends at, the innermost last.
        self._at: defaultdict[str, list[int]] = defaultdict(list)
        self._fences: dict[str, list[int]] = {name: [] for name in _FENCES}
        # How many of the open elements hide what is in them.
        self._hiding = 0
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
        for tags, fence in _ENDS.get(tag, ()):
            self._end(self._innermost(tags, fence))
        if tag == "a":
            # A link does not stand in a link: the next one ends it.
            self.end_link()
        unseen = _hides_itself(tag, values)
        if not self.hidden:
            if tag in _BLOCKS:
                self.parts.append("\n")
            if tag == "li" and not unseen:
                self.parts.append("- ")
        if tag not in _VOID and (tag not in _OF_A_TABLE or self._at["table"]):
            self._push(tag, values, unseen)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """``<div/>`` opens a ``div`` in HTML: the slash says nothing."""
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        """Closes the element of that name a browser closes, and what it
        left open inside. An end tag that closes nothing there closes
        nothing here, so it cannot end a hidden element early."""
        if tag in ("body", "html"):
            return  # What follows still stands in what is open.
        if tag in _FORMATTING:
            self._end_formatting(tag)
        elif tag in _HEADINGS:
            self._end(self._innermost(_HEADINGS, "scope"))
        else:
            self._end(self._innermost((tag,), _fence_of(tag)))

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

    def _push(self, tag: str, values: dict[str, str | None], hides_it: bool) -> None:
        depth = len(self._open)
        self._add(tag, hides_it)
        if (
            tag == "a"
            and not self.hidden
            and (address := _leads_to(values.get("href")))
        ):
            self._link = _Link(depth, address, len(self.parts))

    def _add(self, tag: str, hides_it: bool) -> None:
        depth = len(self._open)
        for name in _FENCES_OF.get(tag, ()):
            self._fences[name].append(depth)
        self._open.append(_Open(tag, hides_it))
        self._at[tag].append(depth)
        self._hiding += hides_it

    def _begin_body(self) -> None:
        self._in_body = True
        self._end(self._innermost(("head",), "head"))

    def _innermost(self, tags: tuple[str, ...], fence: str) -> int | None:
        """Where the innermost open element of ``tags`` stands, None where
        there is none or ``fence`` stands between."""
        at = max((self._at[tag][-1] for tag in tags if self._at[tag]), default=-1)
        fences = self._fences[fence]
        return at if at >= 0 and (not fences or at >= fences[-1]) else None

    def _end_formatting(self, tag: str) -> None:
        """``</b>`` and its like. With a block open inside, the block stays
        open and goes on without the ``b``."""
        at = self._innermost((tag,), "scope")
        if at is None:
            return
        if self._fences["special"] and self._fences["special"][-1] > at:
            if self._link is not None and self._link.depth == at:
                self.end_link()
            element = self._open[at]
            self._hiding -= element.hidden
            self._at[tag].pop()
            element.tag, element.hidden = "", False
            return
        self._end(at)

    def _end(self, at: int | None) -> None:
        """Closes the open elements from the place ``at`` on, and opens
        again what a browser does of them, as far as it hides."""
        if at is None:
            return
        if self._link is not None and self._link.depth >= at:
            self.end_link()
        tag, hiding = self._open[at].tag, self._hiding
        again = self._opened_again(at) if hiding else Counter()
        while len(self._open) > at:
            element = self._open.pop()
            self._hiding -= element.hidden
            if element.tag:
                self._at[element.tag].pop()
                for name in _FENCES_OF.get(element.tag, ()):
                    self._fences[name].pop()
        if not hiding and tag in _BLOCKS:
            self.parts.append("\n")
        for tag, times in again.items():
            for _ in range(min(times, _KEPT_OF_A_TAG)):
                self._add(tag, True)

    def _opened_again(self, at: int) -> Counter[str]:
        """The hidden formatting from the place ``at`` on that a browser
        opens again once it closed: not the one whose own end tag came, and
        none within a cell and its like."""
        own = self._open[at].tag in _FORMATTING
        found: Counter[str] = Counter()
        for element in self._open[at + own :]:
            if element.tag in _ENDS_ITS_FORMATTING:
                break
            if element.hidden and element.tag in _FORMATTING:
                found[element.tag] += 1
        return found


def _hides_itself(tag: str, values: dict[str, str | None]) -> bool:
    """Whether a browser shows nothing of an element with these
    attributes, or a screen reader is told to pass it over."""
    return (
        tag in _INVISIBLE
        or "hidden" in values
        or values.get("aria-hidden") == "true"
        or hides(values.get("style") or "")
    )


def _fence_of(tag: str) -> str:
    """Where the search for the element of an end tag ends."""
    if tag in _CLOSED_IN_SCOPE:
        return "scope"
    if tag in _OF_A_TABLE or tag == "table":
        return "table"
    return {"p": "paragraph", "li": "item", "head": "head"}.get(tag, "special")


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
