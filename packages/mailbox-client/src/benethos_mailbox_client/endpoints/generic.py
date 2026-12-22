"""Any route of the API, for what the endpoints do not cover: the
request as the caller spells it, its answer as JSON as it comes."""

from __future__ import annotations

from typing import Any

from ..calls import Call, as_is, given
from ..errors import ConfigurationError


def request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Call[Any]:
    """Any request, answered with its JSON as it comes, None for no
    content. Parameters and fields that are None are left out. ``path``
    is a path on the service, from its first ``/``: an address of
    another host is refused, so the token never goes there."""
    if not path.startswith("/") or path.startswith("//"):
        raise ConfigurationError(
            "a request names a path on the service, starting with one /"
        )
    if any(char < " " or char == "\x7f" for char in path):
        raise ConfigurationError("a path holds no control character")
    return Call(
        method,
        path,
        as_is,
        params=given(params),
        json=given(json) if json is not None else None,
        headers=dict(headers or {}),
    )
