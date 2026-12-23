"""The body of a request is read once its caller is known: anyone can send
one of the largest size."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.web import limits
from benethos_mailbox_service.web.limits import RequestLimits
from benethos_mailbox_service.web.pages.session import COOKIE

from ...clocks import Seconds
from ...conftest import bearer_for
from ...route_helpers import iter_route_contexts
from .connect_helpers import Connected

BODY = b'{"email": "someone@example.org", "provider": "nothing"}'
WRONG = {"Authorization": "Bearer nope"}


async def _posted(
    app: Any, path: str, headers: Mapping[str, str], body: bytes = BODY
) -> tuple[int, int]:
    """The status of a post, and how many bytes of its body were taken."""
    taken = 0
    status = 0

    async def receive() -> dict[str, Any]:
        nonlocal taken
        taken += len(body)
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]

    named = {"content-type": "application/json", **headers}
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in named.items()],
        "client": ("203.0.113.7", 40000),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    return status, taken


def posted(
    app: Any, path: str, headers: Mapping[str, str], body: bytes = BODY
) -> tuple[int, int]:
    return asyncio.run(_posted(app, path, headers, body))


def _app(settings: Settings, services: Services, signed_in: int, anonymous: int) -> Any:
    app = create_app(settings, services)
    app.state.request_limits = RequestLimits(signed_in, anonymous, Seconds(0.0))
    return app


@pytest.mark.parametrize("headers", [{}, WRONG, {"Authorization": "Basic eDp5"}])
def test_no_body_is_read_of_a_caller_not_known(
    settings: Settings, services: Services, headers: dict[str, str]
) -> None:
    bearer_for(services)  # a service without users answers 503
    app = _app(settings, services, signed_in=0, anonymous=2)
    assert posted(app, "/v1/accounts", headers) == (401, 0)
    # Past the limit of its address.
    assert posted(app, "/v1/accounts", headers) == (429, 0)


def test_no_body_is_read_from_an_address_locked_out(
    settings: Settings, services: Services
) -> None:
    bearer_for(services)
    app = _app(settings, services, signed_in=0, anonymous=0)
    for _ in range(10):
        assert posted(app, "/v1/accounts", WRONG) == (401, 0)
    assert posted(app, "/v1/accounts", WRONG) == (429, 0)


def test_a_body_of_a_known_caller_is_read_and_counts_once(
    settings: Settings, services: Services
) -> None:
    token = bearer_for(services)
    app = _app(settings, services, signed_in=4, anonymous=0)
    # Refused by the shape of the body, so it was read.
    assert posted(app, "/v1/accounts", token) == (422, len(BODY))
    assert posted(app, "/v1/accounts", token) == (422, len(BODY))
    assert posted(app, "/v1/accounts", token) == (429, 0)


def test_no_body_is_read_while_the_authorization_server_is_away() -> None:
    connected = Connected()
    connected.server.away = True
    assert posted(connected.client.app, "/v1/accounts", WRONG) == (503, 0)


def test_a_path_that_does_not_exist_stays_not_found(
    settings: Settings, services: Services
) -> None:
    app = _app(settings, services, signed_in=0, anonymous=0)
    assert posted(app, "/v1/nothing-here", {}) == (404, 0)


def test_a_bug_in_the_check_is_no_body_that_cannot_be_read(
    settings: Settings, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(services.auth, "authenticate", broken)
    app = _app(settings, services, signed_in=0, anonymous=0)
    assert posted(app, "/v1/accounts", WRONG) == (500, 0)


def test_a_form_of_a_sign_in_has_a_small_limit(
    settings: Settings, services: Services
) -> None:
    app = _app(settings, services, signed_in=0, anonymous=0)
    form = {"content-type": "application/x-www-form-urlencoded"}
    fits = b"name=x&password=" + b"y" * 1024
    assert posted(app, "/ui/login", form, fits)[0] == 303
    large = b"name=x&password=" + b"y" * limits.MAX_SIGN_IN_BODY
    assert posted(app, "/ui/login", form, large)[0] == 413
    declared = {**form, "content-length": str(len(large))}
    assert posted(app, "/ui/login", declared, large) == (413, 0)


def test_no_form_without_a_session_is_read_past_the_small_limit(
    settings: Settings, services: Services
) -> None:
    """The framework reads the fields of a form before the page asks for
    its session. One it does not know is none."""
    app = _app(settings, services, signed_in=0, anonymous=0)
    large = b"password=" + b"y" * limits.MAX_SIGN_IN_BODY
    form = {
        "content-type": "application/x-www-form-urlencoded",
        "content-length": str(len(large)),
    }
    paths = {
        re.sub(r"\{\w+\}", "x", context.path)
        for context in iter_route_contexts(app.routes)
        if context.path.startswith("/ui/")
        and "POST" in (getattr(context, "methods", None) or set())
    }
    assert len(paths) > 60
    for held in ({}, {"cookie": f"{COOKIE}=not-known"}):
        taken = {path: posted(app, path, {**form, **held}, large)[1] for path in paths}
        assert {path for path, read in taken.items() if read} == set()


def test_a_form_of_a_known_session_has_the_whole_limit(ui: TestClient) -> None:
    field = "y" * (2 * limits.MAX_SIGN_IN_BODY)
    # Read, and refused for its missing token.
    answer = ui.post("/ui/time-zone", data={"time_zone": field})
    assert answer.status_code not in (413, 500)
