"""The settings of the page saved at once (docs/mailbox-service/concept/settings.md
7.10): every change of one Save, a value set or a setting back to its
default, held to the rule of its kind and to the checks of the start as
a whole, confirmed with one proof and written in one step, a record for
each setting changed.

What was changed the page decides, against what it showed when it was
made, so a field nobody touched is not in a save. A save that changes
nothing asks nothing and writes nothing. A refused value or a wrong
proof writes nothing.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import TypeAdapter, ValidationError

from ...config import Settings
from ...errors import BadRequestError
from ..activity import Actor
from ..auth import AuthService, Proof
from ..rights import Access
from .changes import ADDS, Offered, asks_proof
from .kinds import bounds_of, rule_words, setting_kind, within
from .live import LiveSettings
from .register import ENTRIES
from .values import SettingsRefusedError, rule_alone

T = TypeVar("T")
# A number as the checks of the start read it from a text.
_NUMBER = TypeAdapter(float)
_WHOLE = TypeAdapter(int)


@dataclass(frozen=True, slots=True)
class Edits:
    """What one save changes. ``values``: each setting set, a yes or no as
    a bool, a list as its entries, another as the text typed. ``resets``:
    the settings that go back to their default."""

    values: dict[str, Any] = field(default_factory=dict)
    resets: tuple[str, ...] = ()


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
    while one is refused. ``touched``: every setting of the save, refused
    or not, without one that is at its default already. ``asks``: the save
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

    def review(self, edits: Edits) -> Review:
        """What saving ``edits`` would change, and what it refuses."""
        offered = self._offered()
        for name in [*edits.values, *edits.resets]:
            if name not in offered:
                raise BadRequestError(f"{name} is no setting changed here")
        values: dict[str, Any] = {}
        refused: dict[str, str] = {}
        for name, given in edits.values.items():
            try:
                values[name] = _value(name, offered[name], given, self._fixed(name))
            except BadRequestError as exc:
                refused[name] = exc.message
        resets = [name for name in edits.resets if offered[name].reset]
        touched = (*edits.values, *resets)
        if refused or not (values or resets):
            return Review(refused=refused, touched=touched)
        try:
            _, after, _ = self._live.planned(values, resets)
        except BadRequestError as exc:
            return _refusal(exc, touched)
        before = self._live.newest()
        changes = tuple(
            Change(name, getattr(before, name), getattr(after, name), name in resets)
            for name in [*values, *resets]
        )
        asks = any(asks_proof(change.name) for change in changes)
        return Review(
            changes, values=values, resets=tuple(resets), touched=touched, asks=asks
        )

    async def save(self, access: Access, edits: Edits, proof: Proof) -> int:
        """``edits`` saved after the proof, once for every change. Answers
        how many settings changed, 0 for a save that asked nothing."""
        review = self.review(edits)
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


def _refusal(exc: BadRequestError, touched: tuple[str, ...]) -> Review:
    """What the checks of the start refuse of a save: a rule at its
    setting where its value breaks one alone, else as a whole, with each
    setting by its label."""
    if isinstance(exc, SettingsRefusedError):
        at = {name: rule for name, rule in exc.rules.items() if name in touched}
        if at:
            return Review(refused=at, touched=touched)
        said = exc.together or exc.message
        for name in sorted(exc.names, key=len, reverse=True):
            said = said.replace(name, f'"{ENTRIES[name].label}"')
        return Review(whole=said, touched=touched)
    if exc.field is not None and exc.field in touched:
        rule = rule_alone(exc.field, exc.message)
        return Review(refused={exc.field: rule}, touched=touched)
    return Review(whole=exc.message, touched=touched)


def _value(name: str, offer: Offered, given: Any, fixed: tuple[str, ...]) -> Any:
    """``given`` as the value of ``name``, held to the rule of its kind."""
    if offer.switch:
        return given
    if offer.listed:
        return _entries(given, fixed)
    if offer.choices:
        if given not in offer.choices:
            raise BadRequestError(f"one of {', '.join(offer.choices)}")
        return given
    if offer.number:
        return _number(name, given)
    raise BadRequestError(f"{name} is not changed by a value")


def _entries(entries: list[str], fixed: tuple[str, ...]) -> list[str]:
    twice = [entry for at, entry in enumerate(entries) if entry in entries[:at]]
    if twice:
        raise BadRequestError(f"{twice[0]} stands twice")
    named = [entry for entry in entries if entry in fixed]
    if named:
        raise BadRequestError(f"the configuration names {named[0]} already")
    return entries


def _number(name: str, text: str) -> str:
    """``text`` where it is a number that keeps to the kind and the bounds
    of ``name``, read as the checks of the start read it, a whole number
    without its ".0". Refused where it is empty or no number, and where it
    is inf, nan or past the float's range."""
    if not text:
        raise BadRequestError("a number is not empty")
    number = _read(_NUMBER, text)
    if number is None or not math.isfinite(number):
        raise BadRequestError(f"{text} is no number")
    field = Settings.model_fields[name]
    kind = setting_kind(field.annotation)
    bounds = bounds_of(field.metadata)
    whole = _read(_WHOLE, text) if kind == "integer" else None
    refused = kind == "integer" and whole is None
    if refused or not within(number, kind, bounds):
        raise BadRequestError(rule_words(kind, bounds) or f"{text} is refused")
    return text if whole is None else str(whole)


def _read(kind: TypeAdapter[T], text: str) -> T | None:
    try:
        return kind.validate_python(text)
    except ValidationError:
        return None
