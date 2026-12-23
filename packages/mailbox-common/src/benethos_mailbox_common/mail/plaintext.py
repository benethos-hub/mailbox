"""The plain text of an HTML body, as a reader sees it. Standard library
only.

What a reader would not see is left out: scripts, styles, and elements
hidden by an attribute or by their inline style (``_html/styles.py``).
Blocks go on lines of their own, list items get a dash, the cells of a
row stand apart, and a link keeps its address after its text. An element
marked ``aria-hidden`` is left out as well, though a person sees it:
mails mark with it what repeats or decorates, such as the start of the
text once more. What stands in ``<noscript>`` is shown, since no mail
program runs scripts.

Tags are read as a browser reads them (``_html/elements.py``), also those
of a mail that closes them in the wrong order or not at all. The body
ends an open head, a block an open paragraph, a list item and a table
cell the one before. An end tag closes its element only where a browser
does, so an element that hides goes on hiding until then: ``</span>``
closes no block inside the ``span``, ``</b>`` lets a block inside it stay
open. A tag costs the same however many are open, since a stranger
chooses how deep a mail is nested.

The mail page of the service shows it, the model of the MCP server and
the agents read it (``mail_text``), so a model reads what a person
sees, no more.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from html.parser import HTMLParser

from ._html import elements, styles

# What a browser strips from the ends of an address.
_BLANKS = "".join(map(chr, range(33)))
# An address that leads away: by its scheme, whatever follows the colon,
# or by the two slashes that take over the scheme of the page.
_ON_THE_WEB = re.compile(r"https?:|[/\\]{2}", re.IGNORECASE)
# How often the look of an open element is worked out anew in one mail,
# some seconds in all. What follows is taken as hidden. No mail but one
# made to take long comes near it.
_MOST_ANEW = 1_000_000

_Attributes = dict[str, str | None]


@dataclass(slots=True)
class _Open:
    """An element not closed yet. ``tag`` is empty for one a browser took
    out from around what is still open in it."""

    tag: str
    look: styles.Look
    # How the text straight inside it is shown.
    seen: styles.Seen
    # Where its text starts in the parts.
    start: int


@dataclass(slots=True)
class _Link:
    """The link whose text is read now: its element's place among the
    open ones, its address, and where its text starts in the parts."""

    depth: int
    address: str
    start: int


class UnreadableError(Exception):
    """No text can be made of an HTML body, whatever went wrong on the
    way. The sender chose the body, so it is that one mail's matter: a
    program says so in place of its text and goes on with the next."""


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._open: list[_Open] = []
        # Where the open elements of each tag stand among them, and those
        # each search ends at, the innermost last.
        self._at: defaultdict[str, list[int]] = defaultdict(list)
        self._fences: dict[str, list[int]] = {name: [] for name in elements.FENCES}
        # How many of the open elements are gone with what is in them.
        self._gone = 0
        self._link: _Link | None = None
        self._in_body = False
        # A document without a doctype, or with an old one: a table ends
        # no paragraph.
        self._quirks = True
        # Whether a form is open. A browser drops one within another.
        self._in_form = False
        # The open element that holds text alone.
        self._raw: str | None = None
        # The formatting a browser opens again before the next text, and
        # that of each cell around the one read now.
        self._waiting: list[_Open] = []
        self._around: list[list[_Open]] = []
        # The styles of this mail, most of which come many times.
        self._looks: dict[tuple[str, bool], styles.Look] = {}
        self._anew = 0

    @property
    def hidden(self) -> bool:
        return self._gone > 0 or self._seen().hidden

    def _seen(self) -> styles.Seen:
        return self._open[-1].seen if self._open else _AT_FIRST

    def handle_decl(self, decl: str) -> None:
        if not self._open and not self._in_body:
            self._quirks = elements.in_quirks_mode(decl)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._raw:
            return
        # Of an attribute written twice a browser takes the first.
        values = dict(reversed(attrs))
        if tag not in elements.OF_THE_HEAD and tag not in ("html", "head"):
            self._begin_body()
        if self._comes_to_nothing(tag):
            return
        self._end_before(tag)
        if tag not in elements.BEFORE_FORMATTING:
            self._open_again()
        if not self._gone and tag in elements.NEW_LINE:
            self.parts.append("\n")
        if tag in elements.VOID:
            return
        look = self._look_of(tag, values)
        if not self._gone and not look.gone and tag in elements.BESIDE:
            self.parts.append(" ")
        self._push(tag, values, look)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """``<div/>`` opens a ``div`` in HTML: the slash says nothing. In
        a drawing it closes the element."""
        opened = len(self._open)
        closed = tag in elements.DRAWN or (
            self._drawn() and tag not in elements.BREAKS_OUT
        )
        self.handle_starttag(tag, attrs)
        if closed and len(self._open) > opened:
            self._end(len(self._open) - 1)

    def handle_endtag(self, tag: str) -> None:
        """Closes the element of that name a browser closes, and what it
        left open inside. An end tag that closes nothing there closes
        nothing here, so it cannot end a hidden element early."""
        if self._raw and tag != self._raw:
            return
        if self._raw:
            self._end(self._at[tag][-1])
        elif tag in ("body", "html"):
            return  # What follows still stands in what is open.
        elif tag in elements.FORMATTING:
            self._end_formatting(tag, "scope")
        elif tag in elements.HEADINGS:
            self._end(self._innermost(elements.HEADINGS, "scope"))
        elif tag == "form" and not self._at["template"]:
            self._end_form()
        else:
            self._end(self._innermost((tag,), elements.fence_of(tag)))

    def handle_data(self, data: str) -> None:
        if (not self._open or self._open[-1].tag in ("html", "head")) and data.strip():
            self._begin_body()
        if self._waiting and (data.strip() or not self._between_cells()):
            self._open_again()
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

    def _comes_to_nothing(self, tag: str) -> bool:
        """Whether a browser drops this start tag: a head once the body
        has begun, a part of a table outside of one, a form within a form.
        A form between the cells of a table it closes at once."""
        if tag == "head":
            return self._in_body
        if tag in elements.OF_A_TABLE:
            return not self._at["table"] and not self._drawn()
        if tag != "form" or self._at["template"]:
            return False
        nested, self._in_form = self._in_form, True
        return nested or self._between_cells()

    def _look_of(self, tag: str, values: _Attributes) -> styles.Look:
        """How an element with these attributes shows its text. One a
        screen reader is told to pass over is gone as well."""
        style, lines = values.get("style") or "", tag in elements.WITH_LINES
        look = self._looks.get((style, lines))
        if look is None:
            look = self._looks[style, lines] = styles.look_of(style, lines)
        if (
            tag in elements.INVISIBLE
            or (tag in elements.INVISIBLE_IN_A_DRAWING and self._drawn())
            or (tag == "dialog" and "open" not in values)
            or "hidden" in values
            or values.get("aria-hidden") == "true"
        ):
            return replace(look, gone=True)
        return _by_attributes(look, tag, values)

    def _push(self, tag: str, values: _Attributes, look: styles.Look) -> None:
        depth = len(self._open)
        self._add(tag, look)
        if tag in elements.RAW_TEXT and not self._drawn():
            self._raw = tag
        if self.hidden:
            return
        if tag == "li":
            self.parts.append("- ")
        if tag == "a" and (address := _leads_to(values.get("href"))):
            self._link = _Link(depth, address, len(self.parts))

    def _add(self, tag: str, look: styles.Look) -> None:
        depth = len(self._open)
        for name in elements.FENCES_OF.get(tag, ()):
            self._fences[name].append(depth)
        seen = _as_seen_in(self._seen(), look)
        if tag == "html":
            seen = replace(seen, root=seen.size)
        self._open.append(_Open(tag, look, seen, len(self.parts)))
        self._at[tag].append(depth)
        self._gone += look.gone
        if tag in elements.ENDS_ITS_FORMATTING:
            self._around.append(self._waiting)
            self._waiting = []

    def _begin_body(self) -> None:
        self._in_body = True
        self._end(self._innermost(("head",), "head"))

    def _drawn(self) -> bool:
        """Whether what comes next stands in a drawing, by its rules."""
        drawings, held = self._fences["drawing"], self._fences["HTML in a drawing"]
        return bool(drawings) and (not held or drawings[-1] > held[-1])

    def _between_cells(self) -> bool:
        """Whether what comes next stands in a table and in no cell. A
        part of a table in a drawing, with no table open, is none."""
        around = self._last(elements.PARTS_AROUND_CELLS)
        return bool(self._at["table"]) and around > self._last(elements.CELLS)

    def _last(self, tags: tuple[str, ...]) -> int:
        """Where the innermost open element of ``tags`` stands, else -1."""
        return max((self._at[tag][-1] for tag in tags if self._at[tag]), default=-1)

    def _innermost(self, tags: tuple[str, ...], fence: str) -> int | None:
        """Where the innermost open element of ``tags`` stands, None where
        there is none or ``fence`` stands between."""
        at = self._last(tags)
        fences = self._fences[fence]
        return at if at >= 0 and (not fences or at >= fences[-1]) else None

    def _end_before(self, tag: str) -> None:
        """Closes what a browser closes before it opens ``tag``."""
        for tags, fence in elements.ENDS.get(tag, ()):
            self._end(self._innermost(tags, fence))
        if tag == "table" and not self._quirks:
            self._end(self._innermost(("p",), "new block"))
        if tag == "table" and self._between_cells():
            self._end(self._at[tag][-1])
        if tag in elements.OF_A_TABLE and self._between_cells():
            # What stood between the cells ends as well.
            self._end(self._last(elements.PARTS_AROUND_CELLS) + 1)
        if (
            tag in elements.OF_A_RUBY
            and self._innermost(("ruby",), "new link") is not None
        ):
            self._end_implied()
        if tag in elements.NEVER_NESTED:
            self._end_formatting(tag, "new link")
        if tag == "a":
            self.end_link()
        if tag in elements.HEADINGS and self._open:
            if self._open[-1].tag in elements.HEADINGS:
                self._end(len(self._open) - 1)

    def _end_implied(self, above: int = -1) -> None:
        """Closes the innermost elements whose end tag may be left out, as
        long as they stand above the place ``above``."""
        at = len(self._open)
        while at - 1 > above and self._open[at - 1].tag in elements.IMPLIED_END:
            at -= 1
        if at < len(self._open):
            self._end(at)

    def _end_form(self) -> None:
        """``</form>`` takes the form away and closes nothing in it. What
        is still open there stays part of it, and hidden with it."""
        if not self._in_form:
            return
        self._in_form = False
        at = self._innermost(("form",), "scope")
        if at is None:
            return
        self._end_implied(at)
        if at == len(self._open) - 1:
            self._end(at)
        else:
            self._take_out(at)

    def _end_formatting(self, tag: str, fence: str) -> None:
        """``</b>`` and its like. With a block open inside, the block stays
        open and goes on without the ``b``, which then stands within the
        block, around what it holds so far."""
        for place in range(len(self._waiting) - 1, -1, -1):
            if self._waiting[place].tag == tag:
                del self._waiting[place]
                return
        at = self._innermost((tag,), fence)
        if at is None:
            return
        special = self._fences["special"]
        if not special or special[-1] < at:
            self._end(at, by_its_own_tag=True)
            return
        if self._link is not None and self._link.depth == at:
            self.end_link()
        element = self._open[at]
        look, element.look = element.look, _PLAIN
        self._take_out(at)
        self._gone -= look.gone
        if not look.passes_on:
            return
        if _AT_FIRST.inside(look).hidden:
            block = self._open[special[bisect_left(special, at)]]
            self._take_back(block.start)
        self._look_anew(at)

    def _take_back(self, start: int) -> None:
        """What was shown since is hidden after all."""
        del self.parts[start:]
        if self._link is not None and self._link.start > start:
            self._link = None

    def _take_out(self, at: int) -> None:
        """An element that is no longer found, what is in it still open."""
        element = self._open[at]
        self._at[element.tag].pop()
        for name in elements.FENCES_OF.get(element.tag, ()):
            fences = self._fences[name]
            del fences[bisect_left(fences, at)]
        element.tag = ""

    def _look_anew(self, at: int) -> None:
        """How the text is shown from the place ``at`` on, once the look
        of the element there changed."""
        self._anew += len(self._open) - at
        if self._anew > _MOST_ANEW:
            self._gone += 1  # Never taken back.
            return
        seen = self._open[at - 1].seen if at else _AT_FIRST
        for element in self._open[at:]:
            seen = element.seen = _as_seen_in(seen, element.look)

    def _end(self, at: int | None, by_its_own_tag: bool = False) -> None:
        """Closes the open elements from the place ``at`` on. Formatting
        among them is opened again, but not what its own tag closes."""
        if at is None or at >= len(self._open):
            return
        if self._link is not None and self._link.depth >= at:
            self.end_link()
        tag, gone = self._open[at].tag, self._gone
        closed = self._open[at + by_its_own_tag :]
        while len(self._open) > at or (self._open and not self._open[-1].tag):
            element = self._open.pop()
            self._gone -= element.look.gone
            if element.tag:
                self._at[element.tag].pop()
                for name in elements.FENCES_OF.get(element.tag, ()):
                    self._fences[name].pop()
                if element.tag == self._raw:
                    self._raw = None
                if element.tag in elements.ENDS_ITS_FORMATTING:
                    self._waiting = self._around.pop()
        if not gone and tag in elements.BLOCKS:
            self.parts.append("\n")
        self._keep_formatting(closed)

    def _keep_formatting(self, closed: list[_Open]) -> None:
        """Of the elements just closed, the outermost first, the formatting
        a browser opens again before the next text: none within a cell and
        its like."""
        found = []
        for element in closed:
            if element.tag in elements.ENDS_ITS_FORMATTING:
                break
            if element.tag in elements.FORMATTING:
                found.append(element)
        if not found:
            return
        kept: list[_Open] = []
        times: Counter[tuple[str, bool, bool]] = Counter()
        for element in reversed(found + self._waiting):
            kind = element.tag, element.look.gone, element.look == _PLAIN
            times[kind] += 1
            if times[kind] <= elements.KEPT_OF_A_TAG:
                kept.append(element)
        self._waiting = kept[::-1]

    def _open_again(self) -> None:
        waiting, self._waiting = self._waiting, []
        for element in waiting:
            self._add(element.tag, element.look)


_PLAIN = styles.Look()
_AT_FIRST = styles.Seen()


def _as_seen_in(seen: styles.Seen, look: styles.Look) -> styles.Seen:
    return seen.inside(look) if look.passes_on else seen


def _by_attributes(look: styles.Look, tag: str, values: _Attributes) -> styles.Look:
    """The look with what other attributes than the style say, where the
    style says nothing. Their values are not read: a size a ``font`` names
    can be read, and a colour is one of its own, as that of a link."""
    style = (values.get("style") or "").lower()
    if tag == "font" and values.get("size") and "font" not in style:
        look = replace(look, size=styles.READABLE)
    names_a_colour = {"font": "color", "a": "href"}.get(tag, "")
    if values.get(names_a_colour) and "color" not in style:
        look = replace(look, colour=styles.SOME_COLOUR)
    if look.ground is None and (values.get("bgcolor") or values.get("background")):
        look = replace(look, ground=styles.SOME_GROUND)
    return look


def hides(style: str) -> bool:
    """Whether an inline style hides the element's own text from a reader:
    not shown, too small or too faint to see, pushed off the page, cut to
    nothing, or in the colour of its own background. What hides it in
    Outlook alone (``mso-hide``) does not count: it is how a button is
    written twice, and every other reader sees it. A colour that only
    matches the page around the element is not seen here."""
    look = styles.look_of(style)
    return look.gone or _AT_FIRST.inside(look).hidden


def _leads_to(href: str | None) -> str | None:
    """Where a link leads on the web, as a browser reads ``href``: without
    white space around it and line breaks in it, the scheme in any case or
    left out. None for any other link."""
    if href is None:
        return None
    address = re.sub(r"[\t\r\n]", "", href).strip(_BLANKS)
    return address if _ON_THE_WEB.match(address) else None


def from_html(html: str) -> str:
    """The visible text of an HTML body. Raises ``UnreadableError``, and
    nothing else, where none can be made. It names the kind of the
    failure, never a word of the body."""
    try:
        return _visible_text(html)
    except Exception as exc:
        raise UnreadableError(
            f"no text can be made of the HTML ({type(exc).__name__})"
        ) from None


def _visible_text(html: str) -> str:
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
    beside the HTML in some mails and hides nothing. Raises
    ``UnreadableError`` where ``from_html`` does."""
    if text and text.strip():
        return text
    if html:
        return from_html(html)
    return ""
