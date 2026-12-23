"""Half of a character, a lone surrogate, sent to every text of every body
the API takes. JSON can carry it as an escape. No address, no form and no
answer can, and no store either."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient

from ..body_helpers import Schemas, names, put, texts
from ..nul_helpers import World, url_of
from ..request_helpers import BODIES, QUERIES

HALF = "a\ud800b"
# What shows the records the walk makes and changes.
_LISTS = ("/v1/accounts", "/v1/webhooks", "/v1/users", "/v1/roles")


def walk_the_bodies(world: World, client: TestClient) -> tuple[int, list[str]]:
    """How many texts it was sent in, one at a time, as the administrator,
    and those that ended in a failure of the service: the answer itself,
    or a list asked for after it."""
    sent, failed = 0, []
    document = world.app.openapi()
    for path, item in sorted(document["paths"].items()):
        for method, operation in item.items():
            url = url_of(path, world.ids())
            filters = QUERIES.get(operation["operationId"], {})
            for where, body in _bodies(document, operation):
                answer = client.request(
                    method,
                    url,
                    params=filters,
                    # In ASCII, as escapes: no client can encode it.
                    content=json.dumps(body).encode("ascii"),
                    headers={**world.bearer, "Content-Type": "application/json"},
                )
                sent += 1
                name = f"{method.upper()} {path} {where}"
                # 501 is the account's: its provider cannot do this.
                if answer.status_code >= 500 and answer.status_code != 501:
                    failed.append(f"{name}: {answer.status_code}")
                for shown in _LISTS:
                    after = client.get(shown, headers=world.bearer).status_code
                    if after != 200:
                        failed.append(f"{name}, then GET {shown}: {after}")
    return sent, failed


def _bodies(
    document: dict[str, Any], operation: dict[str, Any]
) -> Iterator[tuple[str, Any]]:
    """The bodies of an operation with it in one text each, or in one name
    a caller chooses itself, and where."""
    taken = operation.get("requestBody", {}).get("content", {})
    schema = taken.get("application/json", {}).get("schema")
    if not schema:
        return
    whole = Schemas(document).smallest(schema)
    body = BODIES.get(operation["operationId"], whole)
    for place in texts(whole):
        yield ".".join(map(str, place)), put(HALF, body, whole, place)
    for *place, _ in names(whole):
        where = ".".join(map(str, place))
        yield f"{where}, a name in it", put({HALF: "x"}, body, whole, tuple(place))
