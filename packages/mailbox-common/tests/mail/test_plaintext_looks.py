"""What of a style passes on to the elements inside, and how a style is
read: held to what a browser shows."""

from __future__ import annotations

import pytest

from benethos_mailbox_common.mail.plaintext import from_html

# As MJML writes it: no gap between the columns, the text of its own size.
NEWSLETTER = """
<!doctype html><html><body><div style="margin:0px auto;max-width:600px;">
<table width="100%"><tbody><tr>
<td style="direction:ltr;font-size:0px;padding:20px 0;text-align:center;">
<!--[if mso | IE]><table><tr><td style="width:600px;"><![endif]-->
<div style="font-size:0px;text-align:left;display:inline-block;width:100%;">
<table width="100%"><tbody><tr><td style="font-size:0px;padding:10px 25px;">
<div style="font-size:13px;line-height:1;color:#000000;">Your order has shipped.</div>
</td></tr></tbody></table></div>
<!--[if mso | IE]></td></tr></table><![endif]-->
</td></tr></tbody></table></div></body></html>
"""


def test_a_newsletter_that_closes_the_gap_between_its_columns() -> None:
    assert from_html(NEWSLETTER) == "Your order has shipped."


@pytest.mark.parametrize(
    ("around", "inside"),
    [
        ("font-size:0", "font-size:13px"),
        ("font-size:0", "font-size:1rem"),
        ("font-size:0", "font-size:medium"),
        ("font-size:0", "font:italic bold 13px/1.5 Arial, sans-serif"),
        ("font-size:.1px", "font-size:30em;font-size:12pt"),
        ("visibility:hidden", "visibility:visible"),
        ("visibility:hidden", "visibility:initial"),
        ("color:transparent", "color:#000"),
        ("color:#fff;background:#fff", "color:#333"),
        ("color:#fff;background:#fff", "background:#333"),
        ("color:#fff;background:#fff", "background:url(x.png)"),
        ("text-indent:-9999px", "text-indent:0"),
    ],
)
def test_an_element_inside_shows_itself_again(around: str, inside: str) -> None:
    html = f'<div style="{around}">x<div style="{inside}">seen</div>x</div>'
    assert from_html(html) == "seen"


@pytest.mark.parametrize(
    ("around", "inside"),
    [
        ("font-size:0", "font-size:2em"),
        ("font-size:0", "font-size:200%"),
        ("font-size:0", "font-size:larger"),
        ("font-size:0", "font-size:inherit"),
        ("font-size:0", "font-size:bogus"),
        ("font-size:0", "color:#000"),
        ("font-size:1px", "font-size:1.5em"),
        ("visibility:hidden", "visibility:inherit"),
        ("color:transparent", "color:inherit"),
        ("color:transparent", "color:rgba(0, 0, 0, 0)"),
        ("color:transparent", "color:#0000"),
        ("color:#fff;background:#fff", "color:white"),
        ("color:#fff;background:#fff", "background:none"),
        # What takes the element away takes all inside with it.
        ("display:none", "display:block"),
        ("opacity:0", "opacity:1"),
        ("max-height:0;overflow:hidden", "max-height:none;font-size:13px"),
        # An indent moves the lines of a block, not a word in one.
        ("text-indent:-9999px", "text-indent:0;display:inline"),
    ],
)
def test_an_element_inside_stays_hidden(around: str, inside: str) -> None:
    html = f'seen<div style="{around}">x<div style="{inside}">x</div>x</div>'
    assert from_html(html) == "seen"


def test_a_size_shrinks_from_element_to_element() -> None:
    half = '<span style="font-size:50%">'
    assert from_html(f"{half}a{half}b{half}c{half}d{half}e") == "abc"


def test_rem_counts_by_the_page() -> None:
    html = '<html style="font-size:0"><p style="font-size:1rem">x'
    assert from_html(html) == ""


@pytest.mark.parametrize(
    ("html", "shown"),
    [
        ('<div style="font-size:0"><font size="3">seen</font>x</div>', "seen"),
        ('<div style="color:transparent"><font color="red">seen</font></div>', "seen"),
        ('<div style="color:transparent"><a href="#x">seen</a></div>', "seen"),
        (
            '<div style="color:transparent"><a href="#x" style="color:inherit">x</a>',
            "",
        ),
        (
            '<div style="color:#fff;background:#fff">x'
            '<table bgcolor="#336699"><tr><td>seen</table></div>',
            "seen",
        ),
    ],
)
def test_other_attributes_than_the_style(html: str, shown: str) -> None:
    assert from_html(html) == shown


@pytest.mark.parametrize(
    "style",
    [
        # A browser drops what it cannot read and keeps the one before.
        "display:none;display:x",
        "display:none;display:block block block",
        "font-size:0;font-size:bogus",
        "font-size:0;font-size:14",
        "font-size:0;font-size:-14px",
        "visibility:hidden;visibility:yes",
        "opacity:0;opacity:x",
        "color:transparent;color:x",
        "color:#fff;background:#fff;background:bogus",
        "max-height:0;max-height:5;overflow:hidden",
        # Escapes and quotes.
        r"display:n\6f ne",
        r"d\69splay:none",
        r"display:\none",
        "display:none;font-family:'a;display:block'",
        "display:none;x:(;display:block)",
        "display:none;{display:block}",
        # Zero in any unit, and nothing beyond the box.
        "max-height:0pt;overflow:hidden",
        "height:0em;overflow:hidden",
        "width:0%;overflow:hidden",
        "height:0;overflow:hidden hidden",
        "height:0;overflow:clip",
        "height:0;overflow-y:hidden",
        "height:0;overflow-x:hidden",
        "height:0;overflow:auto",
        # Other ways to write a size and a place nobody sees.
        "font:0/0 a",
        "font-size:1e-3px",
        "font-size:.001in",
        "position:absolute;left:-99em",
        "color:#fff;background:currentcolor",
        "color:#fff;background:rgb(255, 255, 255)",
    ],
)
def test_other_spellings_a_browser_hides(style: str) -> None:
    html = f'<p>seen</p><div style="{style}">x</div>'
    assert from_html(html) == "seen"


@pytest.mark.parametrize(
    "style",
    [
        "display:none;display:block",
        "display:none;display:inline flow-root",
        "font-size:0;font-size:14px",
        "opacity:0;opacity:50%",
        "height:0;height:auto;overflow:hidden",
        "height:0;overflow:visible",
        "height:0;overflow:hidden;overflow:visible",
        "height:0;overflow-x:clip",
        "color:#fff;background:#fff;background:#333",
        "color:#fff;background:#fff url(x.png) no-repeat top left",
        "font:13px Arial",
        "font:caption",
        "font-family:'a;display:none'",
        "color:rgb(0,0,0)",
    ],
)
def test_other_spellings_a_browser_shows(style: str) -> None:
    assert from_html(f'<div style="{style}">seen</div>') == "seen"


@pytest.mark.parametrize(
    ("style", "shown"),
    [
        # A digit of another script is none: the declaration before holds.
        ("font-size:0;font-size:\u0661\u0666px", False),
        ("font-size:\u0660px", True),
        ("opacity:\u0660", True),
        ("font-size:0;font:\u0661\u0666px Arial", False),
        ("color:#000;background:#000;color:rgb(\u0669\u0669,0,0)", False),
        ("color:#000;background:#000;background:\u0661px", False),
        # Nor is the Kelvin sign a k.
        ("background-color:#000;color:#000;color:pin\u212a", False),
        ("background-color:#000;color:#fff;color:blac&#x212a;", True),
        ("COLOR:#FFF;Background:#fff", False),
    ],
)
def test_a_declaration_is_read_in_ascii_as_a_browser_reads_it(
    style: str, shown: bool
) -> None:
    html = f'<p>a</p><div style="{style}">seen</div>'
    assert from_html(html) == ("a\n\nseen" if shown else "a")


def test_a_button_written_twice_for_outlook_keeps_its_link() -> None:
    html = (
        "<p>Please confirm:</p><!--[if mso]><v:roundrect><center>Confirm</center>"
        '</v:roundrect><![endif]--><a href="https://shop.example/c?t=1" '
        'style="display:inline-block;mso-hide:all;">Confirm</a>'
    )
    assert from_html(html) == "Please confirm:\nConfirm (https://shop.example/c?t=1)"
