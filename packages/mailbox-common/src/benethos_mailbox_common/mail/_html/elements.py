"""The elements of HTML as a browser treats them when a mail opens and
closes them, for :mod:`plaintext`: which are never shown, what the tags
end, and where the search for an open element stops. Standard library
only."""

from __future__ import annotations

import re

# Content of these elements is never shown by a mail client.
INVISIBLE = {
    "script", "style", "head", "title", "template", "noframes", "noembed",
    "iframe", "datalist", "rp",
}  # fmt: skip
# Never shown within a drawing.
INVISIBLE_IN_A_DRAWING = {"desc", "metadata"}
# A line of their own.
BLOCKS = {
    "p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "dl",
    "table", "blockquote", "pre", "hr", "section", "article", "ul", "ol",
}  # fmt: skip
# A new line before them, or a blank: the description of a term stands
# beside it, a cell beside the one before.
NEW_LINE = {*BLOCKS, "dt"}
BESIDE = {"td", "th", "dd"}
VOID = {
    "br", "hr", "img", "meta", "link", "input", "wbr", "col", "area", "base",
    "basefont", "bgsound", "embed", "frame", "keygen", "source", "track",
    "param",
}  # fmt: skip
# What they hold is text alone up to their own end tag.
RAW_TEXT = {
    "iframe", "noembed", "noframes", "script", "style", "textarea", "title",
    "xmp",
}  # fmt: skip
# What may stand in a head. Any other start tag ends it, as a body does.
OF_THE_HEAD = {
    "base", "basefont", "bgsound", "link", "meta", "title", "noscript",
    "noframes", "style", "script", "template",
}  # fmt: skip
# The start tags that end an open paragraph. A table does it in some
# documents alone.
_ENDS_A_PARAGRAPH = {
    "address", "article", "aside", "blockquote", "center", "dd", "details",
    "dialog", "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure",
    "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup",
    "hr", "li", "listing", "main", "menu", "nav", "ol", "p", "plaintext",
    "pre", "search", "section", "summary", "ul", "xmp",
}  # fmt: skip
# The elements made of lines, which an indent moves.
WITH_LINES = (_ENDS_A_PARAGRAPH - {"hr"}) | {"body", "caption", "html", "td", "th"}
# A browser opens these again after an element that closed around them,
# so one that hides goes on hiding. Three of a tag are as many as it
# keeps.
FORMATTING = frozenset({
    "a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small",
    "strike", "strong", "tt", "u",
})  # fmt: skip
KEPT_OF_A_TAG = 3
# None of these stands in one of its kind: the next one ends it.
NEVER_NESTED = {"a", "nobr"}
# But not one within these, which end with what they hold.
ENDS_ITS_FORMATTING = frozenset(
    {"applet", "caption", "marquee", "object", "td", "template", "th"}
)
# Opened before the formatting that waits to be opened again, which then
# stands within them.
BEFORE_FORMATTING = _ENDS_A_PARAGRAPH - {"xmp"} | {
    "body", "caption", "col", "colgroup", "head", "html", "link", "meta",
    "noframes", "param", "rb", "rp", "rt", "rtc", "script", "source", "style",
    "table", "tbody", "td", "template", "tfoot", "th", "thead", "title", "tr",
    "track",
}  # fmt: skip
# An end tag may be left out, and other tags end them on their way.
IMPLIED_END = {
    "", "dd", "dt", "li", "optgroup", "option", "p", "rb", "rp", "rt", "rtc",
}  # fmt: skip
# The parts of a ruby text, each of which ends the one before.
OF_A_RUBY = {"rb", "rp", "rt", "rtc"}
DRAWN = {"math", "svg"}
# Drawings and formulas have rules of their own for their tags: a start
# tag within one ends nothing around it. These parts of them stop the
# search of an end tag as well, and hold HTML again.
_FOREIGN = {
    "annotation-xml", "desc", "foreignobject", "mi", "mn", "mo", "ms",
    "mtext", "title",
}  # fmt: skip
# The tags that end a drawing they stand in.
BREAKS_OUT = {
    "b", "big", "blockquote", "body", "br", "center", "code", "dd", "div",
    "dl", "dt", "em", "embed", "font", "h1", "h2", "h3", "h4", "h5", "h6",
    "head", "hr", "i", "img", "li", "listing", "menu", "meta", "nobr", "ol",
    "p", "pre", "ruby", "s", "small", "span", "strike", "strong", "sub",
    "sup", "table", "tt", "u", "ul", "var",
}  # fmt: skip
# Parts of a table. A browser drops their tags anywhere else.
OF_A_TABLE = frozenset({
    "caption", "col", "colgroup", "tbody", "td", "tfoot", "th", "thead", "tr",
})  # fmt: skip
CELLS = ("caption", "td", "template", "th")
PARTS_AROUND_CELLS = ("table", "tbody", "tfoot", "thead", "tr")
# The elements an end tag closes with whatever they left open inside, as
# long as nothing of ``scope`` stands between.
_CLOSED_IN_SCOPE = frozenset({
    "address", "applet", "article", "aside", "blockquote", "button", "center",
    "dd", "details", "dialog", "dir", "div", "dl", "dt", "fieldset",
    "figcaption", "figure", "footer", "form", "header", "hgroup", "listing",
    "main", "marquee", "menu", "nav", "object", "ol", "pre", "search",
    "section", "summary", "ul",
})  # fmt: skip
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_SCOPE = {
    "applet", "caption", "marquee", "object", "table", "td", "template", "th",
    *_FOREIGN,
}  # fmt: skip
# Every element HTML treats in a way of its own. An end tag of another
# one, such as ``span``, closes nothing across them.
_SPECIAL = {
    *_CLOSED_IN_SCOPE, *HEADINGS, *OF_A_TABLE, *_SCOPE, "body", "head",
    "html", "iframe", "li", "noembed", "noframes", "noscript", "p",
    "plaintext", "script", "select", "style", "textarea", "xmp",
}  # fmt: skip
# Where the search for an open element ends, by what is searched: for an
# end tag, and for what a start tag ends.
FENCES = {
    "scope": _SCOPE,
    "paragraph": {*_SCOPE, "button"},
    "item": {*_SCOPE, "ol", "ul"},
    "table": {"table", "template"},
    "special": _SPECIAL,
    "new block": {*_SCOPE, *DRAWN, "button"},
    "new link": {*_SCOPE, *DRAWN},
    # A browser looks through these alone for the item before.
    "new item": {*_SPECIAL, *DRAWN} - {"address", "div", "li", "p"},
    "new term": {*_SPECIAL, *DRAWN} - {"address", "div", "dd", "dt", "p"},
    "new cell": {*DRAWN, *_FOREIGN, "table", "template"},
    # The body ends an open head, but not from within these.
    "head": {*DRAWN, "script", "style", "template", "title"},
    # What stands in a drawing, up to a part of it that holds HTML.
    "drawing": DRAWN,
    "HTML in a drawing": _FOREIGN,
}
FENCES_OF = {
    tag: [name for name, tags in FENCES.items() if tag in tags]
    for tag in set().union(*FENCES.values())
}
_A_PARAGRAPH = (("p",), "new block")
_A_CELL = (("td", "th"), "new cell")
_A_HEAD_OF_A_TABLE = (("caption", "colgroup"), "new cell")
_A_ROW = (("tr",), "new cell")
_A_PART_OF_A_TABLE = (("tbody", "tfoot", "thead"), "new cell")
# What a start tag ends: elements, and where the search for them ends.
ENDS: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {
    **{tag: (_A_PARAGRAPH,) for tag in _ENDS_A_PARAGRAPH},
    "button": ((("button",), "new link"),),
    "li": ((("li",), "new item"), _A_PARAGRAPH),
    **{tag: ((("dd", "dt"), "new term"), _A_PARAGRAPH) for tag in ("dd", "dt")},
    **{tag: (_A_CELL, _A_HEAD_OF_A_TABLE) for tag in ("td", "th")},
    "tr": (_A_CELL, _A_ROW, _A_HEAD_OF_A_TABLE),
    **{
        tag: (_A_CELL, _A_ROW, _A_PART_OF_A_TABLE, _A_HEAD_OF_A_TABLE)
        for tag in ("caption", "col", "colgroup", "tbody", "tfoot", "thead")
    },
}
# A column stands in its group.
ENDS["col"] = (_A_CELL, _A_ROW, _A_PART_OF_A_TABLE, (("caption",), "new cell"))


# The doctypes of old that put a browser into its quirks mode: those of
# other makers, and of the W3C up to HTML 4.0, or 4.01 without an address.
_OF_OLD = re.compile(
    r"-//(?!w3c//)|html|-//w3c//dtd (?:w3 )?html (?:3|4\.0 (?:transitional|frameset))"
)
_WITHOUT_AN_ADDRESS = re.compile(r"-//w3c//dtd html 4\.01 (?:transitional|frameset)//")
_DOCTYPE = re.compile(
    r"doctype\s+html(?:\s+public\s*[\"']([^\"']*)[\"'])?\s*(\S?)", re.IGNORECASE
)


def in_quirks_mode(declaration: str) -> bool:
    """Whether a browser reads a document of that doctype by the rules of
    old."""
    found = _DOCTYPE.match(declaration)
    if found is None:
        return True
    public, more = (found.group(1) or "").lower(), found.group(2)
    if _WITHOUT_AN_ADDRESS.match(public):
        return not more
    return _OF_OLD.match(public) is not None


def fence_of(tag: str) -> str:
    """Where the search for the element of an end tag ends."""
    if tag in _CLOSED_IN_SCOPE:
        return "scope"
    if tag in OF_A_TABLE or tag == "table":
        return "table"
    return {"p": "paragraph", "li": "item", "head": "head"}.get(tag, "special")
