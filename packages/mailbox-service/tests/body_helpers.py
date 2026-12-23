"""The bodies the operations of the OpenAPI document take, and the places
in them that hold a text."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

# The one name in an object that takes any, such as the credentials of an
# account.
ANY_NAME = "any name"


class Schemas:
    """The smallest body the document takes, where no line of ``BODIES``
    names one, and every place of a body that holds a text."""

    def __init__(self, document: dict[str, Any]) -> None:
        self._document = document

    def _resolved(self, schema: dict[str, Any]) -> dict[str, Any]:
        while True:
            if "$ref" in schema:
                found: Any = self._document
                for part in schema["$ref"].split("/")[1:]:
                    found = found[part]
                schema = found
                continue
            choices = next(
                (schema[k] for k in ("anyOf", "oneOf", "allOf") if k in schema), None
            )
            if choices is None:
                return schema
            schema = next(c for c in choices if c.get("type") != "null")

    def smallest(self, schema: dict[str, Any], depth: int = 0) -> Any:
        schema = self._resolved(schema)
        if "const" in schema:
            return schema["const"]
        if "enum" in schema:
            return schema["enum"][0]
        kind = schema.get("type")
        if kind == "object":
            named = dict(schema.get("properties", {})) if depth < 5 else {}
            if isinstance(others := schema.get("additionalProperties"), dict):
                named[ANY_NAME] = others
            return {
                name: self.smallest(each, depth + 1) for name, each in named.items()
            }
        if kind == "array":
            return [self.smallest(schema["items"], depth + 1)] if depth < 5 else []
        if kind in ("integer", "number"):
            return max(1, schema.get("minimum", 1))
        if kind == "boolean":
            return True
        return "2026-12-22T00:00:00Z" if schema.get("format") == "date-time" else "x"


Place = tuple[str | int, ...]


def texts(body: Any, place: Place = ()) -> Iterator[Place]:
    if isinstance(body, dict):
        for name, value in body.items():
            yield from texts(value, (*place, name))
    elif isinstance(body, list):
        for number, value in enumerate(body):
            yield from texts(value, (*place, number))
    elif isinstance(body, str):
        yield place


def texts_said(body: Any) -> list[tuple[Place, str]]:
    """The places of ``texts`` in ``body``, each with its text."""
    found = []
    for place in texts(body):
        said = body
        for step in place:
            said = said[step]
        found.append((place, said))
    return found


def names(body: Any, place: Place = ()) -> Iterator[Place]:
    """The places of the names a caller chooses itself."""
    if isinstance(body, dict):
        for name, value in body.items():
            if name == ANY_NAME:
                yield (*place, name)
            yield from names(value, (*place, name))
    elif isinstance(body, list):
        for number, value in enumerate(body):
            yield from names(value, (*place, number))


def put(value: Any, body: Any, whole: Any, place: Place) -> Any:
    """``body`` with ``value`` at ``place``. Where it lacks what lies on the
    way there, that comes from ``whole``."""
    made = copy.deepcopy(body)
    node = made
    for step in place[:-1]:
        whole = whole[step]
        if isinstance(node, list):
            if not node:
                node.append(copy.deepcopy(whole))
        else:
            node[step] = node.get(step) or copy.deepcopy(whole)
        node = node[step]
    if isinstance(node, list) and not node:
        node.append(value)
    else:
        node[place[-1]] = value
    return made
