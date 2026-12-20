"""Names of things others gave them, made fit to show: an app's name
comes from whoever registered it, text of a stranger."""

from __future__ import annotations

# The longest name of an app shown, in characters.
MAX_APP_NAME = 80


def app_name(name: str, fallback: str) -> str:
    """The name an app gave itself, to show: no control characters, at
    most ``MAX_APP_NAME`` characters. ``fallback``, its id, when nothing
    is left."""
    shown = "".join(c for c in name if c.isprintable()).strip()
    if len(shown) > MAX_APP_NAME:
        shown = shown[: MAX_APP_NAME - 1].rstrip() + "…"
    return shown or fallback
