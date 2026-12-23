"""Which elements show their text, what a tag ends on its way, and how
the text of a table reads: held to what a browser shows."""

from __future__ import annotations

import random

import pytest

from benethos_mailbox_common.mail.plaintext import from_html

STRICT = "<!doctype html>"
OF_XHTML = (
    '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" '
    '"http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">'
)
OF_OLD = '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.0 Transitional//EN">'


def test_the_cells_of_a_row_stand_apart() -> None:
    html = (
        "<table><tr><th>Qty</th><th>Item</th><th>Price</th></tr>"
        "<tr><td>2</td><td>19</td><td>4.50</td></tr></table>after"
    )
    assert from_html(html) == "Qty Item Price\n\n2 19 4.50\n\nafter"


def test_a_term_stands_beside_its_description() -> None:
    html = "<dl><dt>Name</dt><dd>Ann</dd><dt>Due</dt><dd>1 May</dd></dl>after"
    assert from_html(html) == "Name Ann\nDue 1 May\nafter"


def test_what_no_mail_program_shows() -> None:
    html = (
        "<p>seen</p><noframes>a</noframes><noembed>b</noembed><iframe>c</iframe>"
        "<datalist><option>d</option></datalist><dialog>e</dialog>"
        "<ruby>x<rp>f</rp></ruby><svg><desc>g</desc><metadata>h</metadata></svg>"
    )
    assert from_html(html) == "seen\nx"
    assert from_html("<dialog open>seen</dialog>") == "seen"
    assert from_html("<desc>seen</desc>") == "seen"


@pytest.mark.parametrize(
    ("html", "shown"),
    [
        # What is still open in the form stays part of it.
        (
            "<p>seen</p><form hidden><div>x</form>x "
            '<a href="https://evil.example/">x</a></div><p>and on</p>',
            "seen\n\nand on",
        ),
        ("<form hidden><div>x</div></form>seen", "seen"),
        ("<form hidden><p>x</form>seen", "seen"),
        ("<form><div>a</form>b</div>c", "ab\nc"),
        ("<form hidden><div><form>x</form>x</div></form>seen", "seen"),
        ("<form hidden><table><tr><td>x</form>x</table>x</form>x", ""),
        ("<form hidden><template></form></template>x", ""),
        ("</form>seen", "seen"),
        # Between the cells of a table it is closed at once.
        ("<table><form hidden><tr><td>seen</form></table>", "seen"),
    ],
)
def test_the_end_tag_of_a_form_closes_nothing_in_it(html: str, shown: str) -> None:
    assert from_html(html) == shown


@pytest.mark.parametrize(
    ("html", "shown"),
    [
        ("<a hidden>x<a href='#x'>seen</a> and on", "seen and on"),
        ("<p><a hidden>x<p><a>seen", "seen"),
        ("<p hidden>x<form>seen</form>", "seen"),
        ("<p hidden>x<xmp>seen</xmp>", "seen"),
        ("<table><thead hidden><tr><td>x<tbody><tr><td>seen</table>", "seen"),
        ("<table><tr hidden><td>x<tfoot><tr><td>seen</table>", "seen"),
        ("<table><caption hidden>x<tr><td>seen</table>", "seen"),
        ("<table><tr><td hidden>x<caption>seen</table>", "seen"),
        ("<table><b hidden><tr><td>seen</table>", "seen"),
        ("<table hidden><tr><table><tr><td>seen</table>", "seen"),
        ("<dl><dd hidden>x<dt>seen<dd>and on</dl>", "seen and on"),
        ("<dl><dt hidden>x<dd>seen</dl>", "seen"),
        ("<button hidden>x<button>seen", "seen"),
        ("<h1 hidden>x<h2>seen</h2>", "seen"),
        ("<ruby>a<rp>x<rt>b</ruby>", "ab"),
        ("<head><basefont face='Arial'>seen</head>", "seen"),
        ("<keygen hidden>seen<frame hidden> and on", "seen and on"),
    ],
)
def test_a_start_tag_ends_a_hidden_element(html: str, shown: str) -> None:
    assert from_html(html) == shown


@pytest.mark.parametrize(
    "html",
    [
        "<b hidden>x<p><b>x</p></b>x",
        "<a hidden><svg><a>x</a></svg>x",
        "<dl hidden><dd>x<dl><dt>x</dl>x",
        "<button hidden><object><button>x",
        "<h1 hidden><i><h2>x",
        # Opened again within what follows, so it holds against that.
        '<p><b style="font-size:0">x<div style="font-size:13px">x',
        # Its end tag puts it around what the block holds so far.
        '<b style="font-size:0"><div style="font-size:13px">x</b>',
        "<table><b hidden>x<tr>x",
    ],
)
def test_a_tag_ends_no_hidden_element_a_browser_keeps(html: str) -> None:
    assert from_html(html) == ""


@pytest.mark.parametrize(
    ("html", "shown"),
    [
        ('<svg style="display:none"/>seen', "seen"),
        ("<math hidden/>seen", "seen"),
        ("<svg><g hidden/>seen</svg>", "seen"),
        ("<svg><title/></svg>seen", "seen"),
        # A tag of HTML ends the drawing, and there the slash says nothing.
        ("seen<svg><div hidden/>x", "seen"),
        ("seen<svg><th hidden>x</svg>", "seen"),
    ],
)
def test_the_slash_closes_an_element_of_a_drawing(html: str, shown: str) -> None:
    assert from_html(html) == shown


@pytest.mark.parametrize(
    ("doctype", "ends"),
    [(STRICT, True), (OF_XHTML, True), (OF_OLD, False), ("", False)],
)
def test_a_table_ends_a_paragraph_where_the_doctype_says_so(
    doctype: str, ends: bool
) -> None:
    html = f"{doctype}<p hidden>x<table><tr><td>text</table>"
    assert from_html(html) == ("text" if ends else "")


@pytest.mark.parametrize("tag", ["iframe", "noembed", "noframes", "title"])
def test_a_tag_within_raw_text_closes_nothing(tag: str) -> None:
    html = f"seen<div hidden><{tag}></div></{tag}>x</div>"
    assert from_html(html) == "seen"


@pytest.mark.parametrize("drawing", ["svg", "math"])
@pytest.mark.parametrize(
    "part", ["tr", "td", "tbody", "thead", "tfoot", "caption", "colgroup"]
)
def test_a_table_after_a_part_of_one_in_a_drawing(drawing: str, part: str) -> None:
    html = f"<p>Hello</p><{drawing}><{part}><table><tr><td>x</td></tr></table>"
    assert from_html(html) == "Hello\n\nx"
    assert from_html(f"<{drawing}><{part}/><table><tr><td>x") == "x"
    assert from_html(f"<{drawing}><{part}></{drawing}><table><tr><td>x") == "x"


def test_a_part_of_a_table_in_a_drawing_ends_nothing_hidden() -> None:
    assert from_html('seen<svg><tr><g style="display:none">x<td>x') == "seen"


def test_no_order_of_tags_raises() -> None:
    """Tags in an order nobody would write, opened and closed at random:
    a stranger chooses it, and the text of every mail is read."""
    dice = random.Random(18)
    tags = (
        "a b body button caption col colgroup dd desc div dl dt font "
        "foreignobject form g h1 head html li math mi nobr object option p "
        "rb rp rt ruby script select span style svg table tbody td template "
        "textarea tfoot th thead title tr ul"
    ).split()
    rest = ("", "", "", "/", " hidden", ' style="display:none"', ' href="//x.example"')
    for _ in range(4_000):
        html = "".join(
            dice.choice(
                (f"<{(tag := dice.choice(tags))}{dice.choice(rest)}>", f"</{tag}>", "x")
            )
            for _ in range(dice.randint(2, 25))
        )
        try:
            from_html(html)
        except Exception as exc:  # The document is what one needs to know.
            pytest.fail(f"{html!r} raised {exc!r}")
