"""The colours a style names, for :mod:`styles`: told apart as far as a
text in the colour of its own background needs it. Standard library
only."""

from __future__ import annotations

import re

# No colour at all.
CLEAR = "transparent"
# A background that is more than one colour, such as a picture.
UNKNOWN = "?"
# The words that take the value from elsewhere.
AROUND = frozenset({"inherit", "unset", "revert", "revert-layer", "initial"})

_NAMES = frozenset(
    """
aliceblue antiquewhite aqua aquamarine azure beige bisque black
blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse
chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan
darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta
darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink
deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen
fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey
honeydew hotpink indianred indigo ivory khaki lavender lavenderblush
lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow
lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen
lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime
limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid
mediumpurple mediumseagreen mediumslateblue mediumspringgreen
mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin
navajowhite navy oldlace olive olivedrab orange orangered orchid
palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff
peru pink plum powderblue purple rebeccapurple red rosybrown royalblue
saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue
slateblue slategray slategrey snow springgreen steelblue tan teal thistle
tomato turquoise violet wheat white whitesmoke yellow yellowgreen
buttonface buttontext canvas canvastext field fieldtext graytext highlight
highlighttext linktext visitedtext window windowtext
""".split()
)
_HEX = re.compile(r"#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})")
# In ASCII alone, as all below: a digit of another script is none to a
# browser, which drops the colour.
_COLOUR_CALL = re.compile(
    r"(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix|light-dark)"
    r"\([^;\x80-\U0010ffff]*\)"
)
_RGB = re.compile(
    r"rgba?\((\d{1,3})[ ,]+(\d{1,3})[ ,]+(\d{1,3})(?:[ ,/]+([\d.]+%?))?\)", re.ASCII
)
_NO_ALPHA = re.compile(r"[,/] ?(?:0+(?:\.0*)?|\.0+)%? ?\)$")
# What a background may name beside a colour. Only that it can be read
# matters: it paints something, and what is not known.
_GROUND_WORD = re.compile(
    r"(?:url|(?:repeating-)?(?:linear|radial|conic)-gradient|image-set)\(.*"
    r"|none|(?:no-)?repeat(?:-[xy])?|space|round|top|left|right|bottom|center"
    r"|cover|contain|auto|scroll|fixed|local|(?:border|padding|content)-box|/"
    r"|[+-]?[\d.]+(?:[a-z]+|%)?",
    re.ASCII,
)


def colour(value: str) -> str:
    """A colour in one spelling where that is easily told, ``""`` for what
    is none. One without any colour is ``transparent``."""
    if _HEX.fullmatch(value):
        digits = value[1:]
        if len(digits) < 6:
            digits = "".join(digit * 2 for digit in digits)
        return CLEAR if digits[6:] == "00" else f"#{digits[:6]}"
    if _COLOUR_CALL.fullmatch(value):
        if _NO_ALPHA.search(value) and (value.count(",") != 2 or "/" in value):
            return CLEAR
        if rgb := _RGB.fullmatch(value):
            red, green, blue = (min(int(part), 255) for part in rgb.groups()[:3])
            return f"#{red:02x}{green:02x}{blue:02x}"
        return value
    named = {"white": "#ffffff", "black": "#000000"}.get(value)
    if named or value in _NAMES or value in AROUND:
        return named or value
    return value if value in (CLEAR, "currentcolor") else ""


def ground(value: str) -> str:
    """What a background paints: its colour, ``transparent`` for nothing,
    ``?`` for more than a colour, ``""`` for what cannot be read."""
    if value == "none":
        return CLEAR
    if one := colour(value):
        return one
    words = re.sub(r"\([^()]*(?:\([^()]*\)[^()]*)*\)", "()", value).split()
    readable = all(
        _GROUND_WORD.fullmatch(word)
        or word in _NAMES
        or word == CLEAR
        or _HEX.fullmatch(word)
        or _COLOUR_CALL.fullmatch(word)
        for word in words
    )
    return UNKNOWN if words and readable else ""
