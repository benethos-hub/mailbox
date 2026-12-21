"""The form of the page Settings (docs/mailbox-service/ui/pages.md 4.2):
what it sends read into what the domain takes, and what each field
shows, as the page first made it or as it was typed before a save that
came back.

The form names each setting it holds (``held``), the field as the page
made it (``was.<name>``), its value or values (``s.<name>``) and a tick
to set it back to its default (``reset.<name>``). ``step`` says whether
a Save asks what would change (``review``) or saves with the proof
(``save``)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fastapi import Request

from ...domain.system import Offered, Review, ShownGroup, Typed
from .words import provider_options

HELD = "held"
STEP = "step"
SAVE = "save"

# A list whose entries the service knows: a tick for each, with its word.
TICKED = {"providers": provider_options(())}


@dataclass(frozen=True, slots=True)
class Sent:
    """What the form sent: each setting it holds, and whether it saves."""

    typed: dict[str, Typed]
    saves: bool


@dataclass(frozen=True, slots=True)
class FieldState:
    """What the field of a setting shows. ``values``: its value, or the
    entries of a list that can be taken out. ``was``: the field as the
    page first made it. ``reset``: ticked back to its default.
    ``changed``: it differs from ``was``. ``refused``: the rule its value
    breaks."""

    values: tuple[str, ...]
    was: str
    default: str
    reset: bool = False
    changed: bool = False
    refused: str | None = None

    @property
    def was_entries(self) -> list[str]:
        """The entries of a list as the page first showed them."""
        try:
            entries = json.loads(self.was or "[]")
        except ValueError:
            return []
        return [str(entry) for entry in entries] if isinstance(entries, list) else []


async def sent(request: Request) -> Sent:
    """The settings the form holds, as it sent them."""
    form = await request.form()
    typed = {
        name: Typed(
            tuple(str(value) for value in form.getlist(f"s.{name}")),
            str(form.get(f"was.{name}") or ""),
            bool(form.get(f"reset.{name}")),
        )
        for name in dict.fromkeys(str(name) for name in form.getlist(HELD))
    }
    return Sent(typed, form.get(STEP) == SAVE)


def field_states(
    groups: tuple[ShownGroup, ...],
    offered: dict[str, Offered],
    sent: Sent | None = None,
    review: Review | None = None,
) -> dict[str, FieldState]:
    """What each field of the page shows: the value that applies, or what
    was typed into a form that came back."""
    shown: dict[str, FieldState] = {}
    for group in groups:
        for setting in group.settings:
            offer = offered.get(setting.name) if setting.changeable else None
            if offer is None:
                continue
            values, was = _field(offer, setting.value, setting.fixed or ())
            if setting.name in TICKED:
                values, was = _ticked(TICKED[setting.name], values)
            default = _field(offer, offer.default, ())[1]
            typed = sent.typed.get(setting.name) if sent else None
            if typed is None:
                shown[setting.name] = FieldState(values, was, default)
                continue
            entries = typed.values
            if offer.listed:
                entries = tuple(value.strip() for value in entries if value.strip())
            shown[setting.name] = FieldState(
                entries,
                typed.was,
                default,
                typed.reset,
                review is not None and setting.name in review.touched,
                review.refused.get(setting.name) if review else None,
            )
    return shown


def _field(
    offer: Offered, value: Any, fixed: tuple[str, ...]
) -> tuple[tuple[str, ...], str]:
    """The values of a field for ``value``, and the field as one text."""
    if offer.switch:
        return (("1",), "1") if value else ((), "")
    if offer.listed:
        entries = [entry for entry in value or [] if entry not in fixed]
        return tuple(entries), json.dumps(entries)
    text = "" if value is None else number_text(value)
    return (text,), text


def _ticked(
    known: list[tuple[str, str]], values: tuple[str, ...]
) -> tuple[tuple[str, ...], str]:
    """The entries of a ticked list in the order of its ticks, as the page
    sends them back untouched. An entry the service does not know has no
    tick and stays until the list is changed."""
    named = {value.strip().lower() for value in values}
    entries = [kind for kind, _ in known if kind in named]
    return tuple(entries), json.dumps(entries)


def number_text(value: Any) -> str:
    """A value as a person types it: a whole number without ".0"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
