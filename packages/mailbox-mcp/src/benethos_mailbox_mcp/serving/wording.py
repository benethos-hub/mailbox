"""The tools as a program per caller lists them. It takes a file to
attach by its content or a URL, never by a path, so where the code
describes a path as well, the list says the words of ``tools.BY_URL``
instead. Nothing else of a tool changes. The token program lists the
tools as their code describes them."""

from __future__ import annotations

from typing import Any

from mcp.types import Tool as Listed

from ..tools import BY_URL


def by_url(tool: Listed) -> Listed:
    """``tool`` with every text of the token program in ``BY_URL`` said
    as a program per caller says it, in its description and its schema."""
    dumped = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
    return Listed.model_validate(_worded(dumped))


def _worded(value: Any) -> Any:
    if isinstance(value, str):
        for said, instead in BY_URL.items():
            value = value.replace(said, instead)
        return value
    if isinstance(value, dict):
        return {key: _worded(each) for key, each in value.items()}
    if isinstance(value, list):
        return [_worded(each) for each in value]
    return value
