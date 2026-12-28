"""``HEAD`` is taken by no route, for both front ends.

FastAPI answers it on every ``GET`` route by running the route and
dropping the body. Some of ours do something once: a link to an
attachment is used up, a sign-in at a provider is finished. A program
that only looks at an address first, as a chat does for a preview, must
not set that off."""

from __future__ import annotations

from collections.abc import Mapping

from fastapi import Request
from starlette.exceptions import HTTPException


def refuse_head(request: Request) -> None:
    """A dependency of the app, so it runs on every route and before any
    other. The files of the UI are no route of FastAPI and keep theirs."""
    if request.method == "HEAD":
        raise HTTPException(405, headers={"Allow": "GET"})


def allowed(headers: Mapping[str, str] | None) -> dict[str, str] | None:
    """The headers of a refusal by the framework, whose ``Allow`` names
    ``HEAD`` beside every ``GET``, without it."""
    if headers is None:
        return None
    return {
        name: ", ".join(m for m in value.split(", ") if m != "HEAD")
        if name.lower() == "allow"
        else value
        for name, value in headers.items()
    }
