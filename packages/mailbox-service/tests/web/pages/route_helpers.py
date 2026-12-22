"""The routes of an app as tests walk them."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

try:
    from fastapi.routing import iter_route_contexts
except ImportError:  # An older FastAPI lists every route flat, with its path.

    def iter_route_contexts(routes: Sequence[Any]) -> Iterator[Any]:
        return iter(routes)


__all__ = ["iter_route_contexts"]
