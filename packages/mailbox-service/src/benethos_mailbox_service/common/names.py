"""Names: the one rule of a name a person gives, two spellings of one
name, and the names others gave their things made fit to show: an app's
name comes from whoever registered it, text of a stranger."""

from __future__ import annotations

import re
import unicodedata

from benethos_mailbox_common.values import text

# The longest name of an app shown, in characters.
MAX_APP_NAME = 80
# Half of a surrogate pair on its own: JSON can carry it, UTF-8 cannot.
_HALF = re.compile(r"[\ud800-\udfff]")


def breaks_line(what: str, value: str) -> str | None:
    """Why ``value`` cannot be ``what``, such as the name of a user: a
    character that breaks its line or that nobody sees, named with its
    place. None for a value without one."""
    found = text.control_in(value)
    if found is None:
        return None
    return (
        f"{what} must not hold a line break, a control character or an "
        f"invisible mark: {found}"
    )


def half_character(value: str) -> bool:
    """Whether ``value`` holds a lone surrogate, half of a character: no
    store and no answer can write it."""
    return _HALF.search(value) is not None


def whole(value: str) -> str:
    """``value`` with U+FFFD in the place of each half of a character, so
    that an answer can write it."""
    return _HALF.sub("\ufffd", value)


def name_folded(name: str) -> str:
    """``name`` as two spellings of one name are compared: regardless of
    case, of the spaces around it and of the form Unicode writes it in, a
    letter with its accent in one character or in two, a space that does
    not break."""
    once = unicodedata.normalize("NFKC", name).casefold()
    return unicodedata.normalize("NFKC", once).strip()


def app_name(name: str, fallback: str) -> str:
    """The name an app gave itself, to show: no control characters, at
    most ``MAX_APP_NAME`` characters. ``fallback``, its id, when nothing
    is left."""
    shown = "".join(c for c in name if c.isprintable()).strip()
    if len(shown) > MAX_APP_NAME:
        shown = shown[: MAX_APP_NAME - 1].rstrip() + "…"
    return shown or fallback
