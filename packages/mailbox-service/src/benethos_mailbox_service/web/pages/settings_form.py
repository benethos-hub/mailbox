"""The form of the page Settings (docs/mailbox-service/ui/pages.md 4.2):
what it sends read into the changes the domain takes, and what each
field shows, as the page first made it or as it was typed before a save
that came back.

A change is what the form holds against what the page showed when it
was made. So a field nobody touched never writes, also after another
change moved the stored value.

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

from ...domain.settings import Edits, Offered, Review, ShownGroup
from ...errors import BadRequestError
from .forms import entries_of, text_of
from .words import provider_options

HELD = "held"
STEP = "step"
SAVE = "save"

# A list whose entries the service knows: a tick for each, with its word.
TICKED = {"providers": provider_options(())}


@dataclass(frozen=True, slots=True)
class Typed:
    """One setting as the form sends it. ``values``: its field, or its
    fields for a list, a tick sent as ``1``. ``was``: the field as the
    page made it, a list as JSON. ``reset``: back to its default."""

    values: tuple[str, ...]
    was: str
    reset: bool = False

    @property
    def text(self) -> str:
        return self.values[0].strip() if self.values else ""

    @property
    def entries(self) -> tuple[str, ...]:
        """The entries of a list, an empty field left out."""
        return tuple(value.strip() for value in self.values if value.strip())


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
            tuple(entries_of(form, f"s.{name}")),
            text_of(form, f"was.{name}", strip=False),
            bool(text_of(form, f"reset.{name}")),
        )
        for name in dict.fromkeys(entries_of(form, HELD))
    }
    return Sent(typed, form.get(STEP) == SAVE)


def edits_of(typed: dict[str, Typed], offered: dict[str, Offered]) -> Edits:
    """What the form changes: each setting it holds otherwise than the
    page showed it. One the page does not offer is handed on, for the
    domain to refuse."""
    values: dict[str, Any] = {}
    resets: list[str] = []
    for name, each in typed.items():
        offer = offered.get(name)
        if each.reset:
            resets.append(name)
        elif offer is None:
            values[name] = each.text
        elif offer.switch:
            on = "1" in each.values
            if on != (each.was == "1"):
                values[name] = on
        elif offer.listed:
            if list(each.entries) != _shown_entries(name, each.was):
                values[name] = list(each.entries)
        elif not _unchanged(each.text, each.was.strip(), offer):
            values[name] = each.text
    return Edits(values, tuple(resets))


def _unchanged(text: str, was: str, offer: Offered) -> bool:
    """Whether a field holds what the page showed. 8 and 8.0 are one
    number."""
    if text == was or not offer.number:
        return text == was
    try:
        return float(text) == float(was)
    except ValueError:
        return False


def _shown_entries(name: str, was: str) -> list[str]:
    try:
        entries: list[str] = json.loads(was or "[]")
    except ValueError:
        raise BadRequestError(f"{name}: the page sent no list it showed") from None
    return entries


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
            shown[setting.name] = FieldState(
                typed.entries if offer.listed else typed.values,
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
