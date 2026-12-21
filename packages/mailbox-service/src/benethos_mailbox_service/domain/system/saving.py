"""The settings of the page saved at once (docs/mailbox-service/concept/settings.md
7.10): every change of one Save, a value set or a setting back to its
default, held to the rule of its kind and to the checks of the start as
a whole, confirmed with one proof and written in one step, a record for
each setting changed.

A change is what the form holds against what the page showed when it
was made. So a field nobody touched never writes, also after another
change moved the stored value. A save that changes nothing asks nothing
and writes nothing. A refused value or a wrong proof writes nothing.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...config import Settings
from ...errors import BadRequestError
from ..activity import Actor
from ..auth import AuthService, Proof
from ..rights import Access
from .changes import ADDS, Offered, asks_proof
from .kinds import bounds_of, rule_words, setting_kind, within
from .live import LiveSettings


@dataclass(frozen=True, slots=True)
class Typed:
    """One setting as the form sends it. ``values``: its field, or its
    fields for a list, a tick sent as ``1``. ``was``: the field as the
    page made it, a list as JSON. ``reset``: back to its default."""

    values: tuple[str, ...]
    was: str
    reset: bool = False


@dataclass(frozen=True, slots=True)
class Change:
    """One setting a save changes: what applies now, what will, and
    whether it goes back to its default."""

    name: str
    before: Any
    after: Any
    reset: bool = False


@dataclass(frozen=True, slots=True)
class Review:
    """What a save would do. ``changes``: each setting it changes.
    ``refused``: by setting, the rule its value breaks. ``whole``: why the
    values do not hold together, None where they do. Nothing is saved
    while one is refused. ``touched``: every setting the form holds
    otherwise than the page showed it, refused or not. ``asks``: the save
    asks the proof."""

    changes: tuple[Change, ...] = ()
    refused: dict[str, str] = field(default_factory=dict)
    whole: str | None = None
    touched: tuple[str, ...] = ()
    asks: bool = False
    values: dict[str, Any] = field(default_factory=dict)
    resets: tuple[str, ...] = ()

    @property
    def holds(self) -> bool:
        return not self.refused and self.whole is None


# A value the form holds as the page showed it.
_SAME = object()


class Saving:
    """The save of the page, on ``live``, confirmed through ``auth``.
    ``offered``: what the page offers for each setting it changes."""

    def __init__(
        self,
        live: LiveSettings,
        auth: AuthService,
        offered: Callable[[], dict[str, Offered]],
    ) -> None:
        self._live = live
        self._auth = auth
        self._offered = offered

    def review(self, typed: dict[str, Typed]) -> Review:
        """What saving ``typed`` would change, and what it refuses."""
        offered = self._offered()
        values: dict[str, Any] = {}
        resets: list[str] = []
        refused: dict[str, str] = {}
        for name, each in typed.items():
            offer = offered.get(name)
            if offer is None:
                raise BadRequestError(f"{name} is no setting changed here")
            if each.reset:
                if offer.reset:
                    resets.append(name)
                continue
            try:
                value = _value(name, offer, each, self._fixed(name))
            except BadRequestError as exc:
                refused[name] = exc.message
                continue
            if value is not _SAME:
                values[name] = value
        touched = tuple(name for name in typed if name in {*values, *resets, *refused})
        if refused or not (values or resets):
            return Review(refused=refused, touched=touched)
        try:
            _, after, _ = self._live.planned(values, resets)
        except BadRequestError as exc:
            return Review(whole=exc.message, touched=touched)
        before = self._live.newest()
        changes = tuple(
            Change(name, getattr(before, name), getattr(after, name), name in resets)
            for name in [*values, *resets]
        )
        asks = any(asks_proof(change.name) for change in changes)
        return Review(
            changes, values=values, resets=tuple(resets), touched=touched, asks=asks
        )

    async def save(self, access: Access, typed: dict[str, Typed], proof: Proof) -> int:
        """``typed`` saved after the proof, once for every change. Answers
        how many settings changed, 0 for a save that asked nothing."""
        review = self.review(typed)
        if not review.holds:
            said = [f"{name}: {rule}" for name, rule in review.refused.items()]
            raise BadRequestError("; ".join(said) or str(review.whole))
        if not review.changes:
            return 0
        if review.asks:
            await self._auth.reconfirm(access, proof.password, proof.code, proof.answer)
        self._live.save(review.values, review.resets, Actor.of(access))
        return len(review.changes)

    def _fixed(self, name: str) -> tuple[str, ...]:
        """The entries the configuration names for a setting that adds to
        them: they always apply and are not sent."""
        return tuple(getattr(self._live.start, name)) if name in ADDS else ()


def _value(name: str, offer: Offered, each: Typed, fixed: tuple[str, ...]) -> Any:
    """The value ``each`` sets ``name`` to, held to the rule of its kind,
    or ``_SAME`` where it is as the page showed it."""
    if offer.switch:
        on = "1" in each.values
        return _SAME if on == (each.was == "1") else on
    if offer.listed:
        return _listed(name, each, fixed)
    text = each.values[0].strip() if each.values else ""
    if text == each.was.strip():
        return _SAME
    if offer.choices:
        if text not in offer.choices:
            raise BadRequestError(f"one of {', '.join(offer.choices)}")
        return text
    if offer.number:
        number = _typed_number(text)
        # 8 and 8.0 are one number: the same as the page showed it.
        if number == _number(each.was):
            return _SAME
        return _held_to_bounds(name, number, text)
    raise BadRequestError(f"{name} is not changed by a value")


def _listed(name: str, each: Typed, fixed: tuple[str, ...]) -> Any:
    entries = [value.strip() for value in each.values if value.strip()]
    try:
        was = json.loads(each.was or "[]")
    except json.JSONDecodeError:
        raise BadRequestError(f"{name}: the page sent no list it showed") from None
    if entries == was:
        return _SAME
    twice = [entry for at, entry in enumerate(entries) if entry in entries[:at]]
    if twice:
        raise BadRequestError(f"{twice[0]} stands twice")
    named = [entry for entry in entries if entry in fixed]
    if named:
        raise BadRequestError(f"the settings file names {named[0]} already")
    return entries


def _typed_number(text: str) -> float:
    """``text`` as the number of a setting. Refused where it is empty or
    no number, and where it is inf, nan or past the float's range."""
    if not text:
        raise BadRequestError("a number is not empty")
    number = _number(text)
    if number is None or not math.isfinite(number):
        raise BadRequestError(f"{text} is no number")
    return number


def _number(text: str) -> float | None:
    """``text`` as a number, None where it is none."""
    try:
        return float(text.strip())
    except ValueError:
        return None


def _held_to_bounds(name: str, number: float, text: str) -> str:
    """``text`` where ``number`` keeps to the kind and the bounds of
    ``name``, a whole number without its ".0". Refused with the rule in
    words otherwise."""
    field = Settings.model_fields[name]
    kind = setting_kind(field.annotation)
    bounds = bounds_of(field.metadata)
    if not within(number, kind, bounds):
        raise BadRequestError(rule_words(kind, bounds) or f"{text} is refused")
    return str(int(number)) if kind == "integer" else text
