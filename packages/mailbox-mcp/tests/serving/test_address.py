"""The address of the server over HTTP: with a slash at its end it is
the same address, behind the same door, and no answer is a redirect. A
redirect would name ``http://`` behind a proxy on another machine, whose
word on the scheme is not taken."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from starlette.testclient import TestClient

from benethos_mailbox_mcp.callers import Way, protected
from benethos_mailbox_mcp.serving import guards, server
from benethos_mailbox_mcp.serving import http as http_serving

from ..callers_helpers import ALICE, Service, app_of
from .http_helpers import INITIALIZE, MCP_HEADERS, client_away

BEHIND_A_PROXY = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "192.0.2.7"}
PUBLIC = "https://mcp.example.org/mcp"


def _token(path: str = "/mcp") -> Any:
    return http_serving.http_app(
        server.build_server([], client_away),
        path=path,
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=ALICE,
    )


def _passthrough() -> Any:
    return app_of(Service())


def _oauth() -> Any:
    service = Service()
    connection = {"app_id": "app", "app_name": "app", "resources": [PUBLIC]}
    status, me = service.answers[ALICE]
    service.answers[ALICE] = (status, {**me, "connection": connection})
    shown = protected.Protected(PUBLIC, "https://auth.example.org")
    return app_of(service, way=Way(PUBLIC), protected=shown)


PROGRAMS = pytest.mark.parametrize("program", [_token, _passthrough, _oauth])


def _asked(
    app: Any,
    path: str,
    token: str | None = None,
    host: str = "127.0.0.1:8000",
    method: str = "POST",
) -> Any:
    headers = {**MCP_HEADERS, **BEHIND_A_PROXY, "Host": host}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    with TestClient(app, follow_redirects=False) as client:
        body = INITIALIZE if method == "POST" else None
        answer = client.request(method, path, json=body, headers=headers)
    assert "location" not in answer.headers
    return answer


@PROGRAMS
def test_a_slash_at_the_end_is_the_same_address(program: Callable[[], Any]) -> None:
    for path in ("/mcp", "/mcp/"):
        answer = _asked(program(), path, ALICE)
        assert answer.status_code == 200, path
        assert "benethos-mailbox-mcp" in answer.text


@PROGRAMS
@pytest.mark.parametrize(
    ("token", "host", "status"),
    [
        (None, "127.0.0.1:8000", 401),
        ("wrong", "127.0.0.1:8000", 401),
        (ALICE, "evil.example", 421),
    ],
)
def test_a_slash_at_the_end_is_no_way_around_the_door(
    program: Callable[[], Any], token: str | None, host: str, status: int
) -> None:
    plain = _asked(program(), "/mcp", token, host)
    slashed = _asked(program(), "/mcp/", token, host)
    assert plain.status_code == slashed.status_code == status
    assert plain.content == slashed.content
    challenge = "www-authenticate"
    assert plain.headers.get(challenge) == slashed.headers.get(challenge)


@PROGRAMS
@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_another_path_is_not_found_and_never_a_redirect(
    program: Callable[[], Any], method: str
) -> None:
    for path in ("/mcp//", "/other/", "/mcp/other/", "/"):
        assert _asked(program(), path, ALICE, method=method).status_code == 404, path


@pytest.mark.parametrize("path", ["/mcp/connector", "/mcp/connector/"])
def test_a_path_set_with_a_slash_is_served_without_one_too(path: str) -> None:
    for asked in ("/mcp/connector", "/mcp/connector/"):
        assert _asked(_token(path), asked, ALICE).status_code == 200, asked


def test_the_root_as_the_path_is_served() -> None:
    assert _asked(_token("/"), "/", ALICE).status_code == 200
