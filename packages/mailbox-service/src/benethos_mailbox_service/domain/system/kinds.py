"""What a field of ``Settings`` holds, as an answer names it, and the
values it may take, read from its type alone."""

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
