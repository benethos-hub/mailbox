"""The tools as a program lists them, where that differs from what their
code says. A program per caller takes a file to attach by its content or
a URL, never by a path, so where the code describes a path as well, its
list says the words of ``tools.BY_URL`` instead. A server whose largest
file to hand over is set names that bound in place of the tool's own.
Nothing else of a tool changes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from mcp.types import Tool as Listed

from ..tools import BY_URL, UP_TO, up_to


def by_url(tool: Listed) -> Listed:
    """``tool`` with every text of the token program in ``BY_URL`` said
    as a program per caller says it, in its description and its schema."""
    return _said(tool, BY_URL)


def worded(
    per_caller: bool, as_file_bytes: int | None
) -> Callable[[Listed], Listed] | None:
    """How a server says each tool: by a URL alone for a program per
    caller, and with ``as_file_bytes`` as the largest file where that is
    set. None for a server that lists the tools as their code describes
    them."""
    words = dict(BY_URL) if per_caller else {}
    bound = up_to(as_file_bytes)
    if bound is not None:
        words[UP_TO] = bound
    if not words:
        return None
    return lambda tool: _said(tool, words)


def _said(tool: Listed, words: Mapping[str, str]) -> Listed:
    dumped = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
    return Listed.model_validate(_worded(dumped, words))


def _worded(value: Any, words: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        for said, instead in words.items():
            value = value.replace(said, instead)
        return value
    if isinstance(value, dict):
        return {key: _worded(each, words) for key, each in value.items()}
    if isinstance(value, list):
        return [_worded(each, words) for each in value]
    return value
