"""What a field of ``Settings`` holds, as an answer names it, the
values it may take, read from its type, and the bounds of a number with
its rule in words."""

from __future__ import annotations

import types
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import SecretStr

# What a field holds, as an answer names it.
Kind = Literal["integer", "number", "boolean", "text", "list", "secret"]


def setting_kind(annotation: Any) -> Kind:
    """What a field holds, as an answer names it."""
    found = [arg for arg in _parts(annotation) if arg is not type(None)]
    if any(arg is SecretStr for arg in found):
        return "secret"
    if any(get_origin(arg) is list for arg in found):
        return "list"
    if bool in found:
        return "boolean"
    if int in found:
        return "integer"
    if float in found:
        return "number"
    return "text"


def _parts(annotation: Any) -> tuple[Any, ...]:
    if get_origin(annotation) in (Union, types.UnionType):
        return get_args(annotation)
    return (annotation,)


def choices_of(annotation: Any) -> tuple[str, ...] | None:
    """The values a field may take, where its type names them."""
    for arg in _parts(annotation):
        if get_origin(arg) is Literal:
            return tuple(str(choice) for choice in get_args(arg))
    return None


# The bounds of a field as pydantic keeps them, and their names here.
_BOUNDS = (("ge", "minimum"), ("gt", "exclusive_minimum"), ("le", "maximum"))


def bounds_of(metadata: list[Any]) -> dict[str, float]:
    """The bounds of a field, by ``minimum``, ``exclusive_minimum`` and
    ``maximum``."""
    found: dict[str, float] = {}
    for item in metadata:
        for attribute, name in _BOUNDS:
            bound = getattr(item, attribute, None)
            if isinstance(bound, int | float):
                found[name] = float(bound)
    return found


def rule_words(kind: Kind, bounds: dict[str, float]) -> str | None:
    """The rule of a number in words, "a whole number, at least 1" or "a
    number above 0". None for another kind."""
    if kind not in ("integer", "number"):
        return None
    parts = ["a whole number" if kind == "integer" else "a number"]
    if "minimum" in bounds:
        parts.append(f"at least {_number(bounds['minimum'])}")
    if "exclusive_minimum" in bounds:
        parts[0] += f" above {_number(bounds['exclusive_minimum'])}"
    if "maximum" in bounds:
        parts.append(f"at most {_number(bounds['maximum'])}")
    return ", ".join(parts)


def within(number: float, kind: Kind, bounds: dict[str, float]) -> bool:
    """Whether ``number`` keeps to the kind and the bounds."""
    if kind == "integer" and not number.is_integer():
        return False
    if "minimum" in bounds and number < bounds["minimum"]:
        return False
    if "exclusive_minimum" in bounds and number <= bounds["exclusive_minimum"]:
        return False
    return not ("maximum" in bounds and number > bounds["maximum"])


def _number(bound: float) -> str:
    return str(int(bound)) if bound.is_integer() else str(bound)
