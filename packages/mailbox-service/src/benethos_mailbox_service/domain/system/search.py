"""The search of the page Settings (docs/mailbox-service/concept/settings.md
7.10): the settings whose words hold a text, each under its group.

A setting matches by its label, its line of help, its name, its
variable and its shown value, a list entry by entry. A group matches by
its title and its description, and then lists all its settings. Case is
ignored and a part of a word is enough. A secret has no shown value, so
whether it is set is never searched. The page's search in the browser
looks in the same words, which ``setting_words`` and ``group_words``
give it. The search is the page's alone:
``GET /v1/settings`` answers everything. Two filters narrow it as well:
one group, and the settings not at their default.
"""

from __future__ import annotations

from dataclasses import replace

from .settings import Shown, ShownGroup, ShownSettings, Value

# The longest text searched: a longer one is cut, not refused.
LONGEST = 100


def matching(settings: ShownSettings, text: str) -> ShownSettings:
    """``settings`` with only the groups and settings that hold ``text``,
    the groups without a match left out. An empty text matches all."""
    wanted = text.strip()[:LONGEST].casefold()
    if not wanted:
        return settings
    groups = tuple(
        found
        for group in settings.groups
        if (found := _group(group, wanted)) is not None
    )
    return replace(settings, groups=groups)


def setting_words(setting: Shown) -> str:
    """The words a setting is found by, one per line, case folded."""
    return "\n".join(_setting_words(setting)).casefold()


def group_words(group: ShownGroup) -> str:
    """The words a group is found by, one per line, case folded."""
    return "\n".join(_group_words(group)).casefold()


def _group(group: ShownGroup, wanted: str) -> ShownGroup | None:
    if _holds(wanted, *_group_words(group)):
        return group
    hits = tuple(s for s in group.settings if _holds(wanted, *_setting_words(s)))
    return replace(group, settings=hits) if hits else None


def _group_words(group: ShownGroup) -> tuple[str, ...]:
    return (group.title, group.description)


def _setting_words(setting: Shown) -> tuple[str, ...]:
    words = (setting.label, setting.help, setting.name, setting.variable)
    return (*words, *_value_words(setting.value))


def _value_words(value: Value) -> tuple[str, ...]:
    """The shown value in the words of the page."""
    if value is None:
        return ()
    if isinstance(value, bool):
        return ("yes" if value else "no",)
    if isinstance(value, list):
        return tuple(value)
    return (str(value),)


def _holds(wanted: str, *words: str) -> bool:
    return any(wanted in word.casefold() for word in words)


def narrowed(settings: ShownSettings, group: str, moved: bool) -> ShownSettings:
    """``settings`` with only the group named ``group``, where one is
    named, and with ``moved`` only the settings not at their default, the
    groups left empty left out."""
    groups = tuple(g for g in settings.groups if not group or g.name == group)
    if moved:
        groups = tuple(
            replace(g, settings=kept)
            for g in groups
            if (kept := tuple(s for s in g.settings if s.origin != "default"))
        )
    return replace(settings, groups=groups)
