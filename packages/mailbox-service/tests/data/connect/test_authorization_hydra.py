"""Hydra behind the seam, its admin API mocked: each call with its path
and its body, and what the module makes of the answer."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.connect import (
    AuthorizationServer,
    HandsSignIn,
    HydraAuthorizationServer,
    KeepsConnections,
)
from benethos_mailbox_service.data.connect.hydra import MOST_PAGES, PAGE_SIZE
from benethos_mailbox_service.data.protocols import BesideClient
from benethos_mailbox_service.errors import (
    ConnectError,
    ConnectUnavailableError,
    NotFoundError,
)

ADMIN = "http://127.0.0.1:4445"
MCP = "https://mcp.example.org/mcp"
CLIENT = {
    "client_id": "app-1",
    "client_name": "An app",
    "redirect_uris": ["https://claude.example/back"],
}
# Values of the kind the server and the browser pass around: never in
# an error the module raises.
CHALLENGE = "a-challenge-value"
TOKEN = "a-token-value"  # pragma: allowlist secret

Handler = Callable[[httpx.Request], httpx.Response]


class Admin:
    """The admin API: what it was asked, and what it answers."""

    def __init__(self, answer: Handler) -> None:
        self.asked: list[httpx.Request] = []
        self._answer = answer

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return self._answer(request)

    @property
    def last(self) -> httpx.Request:
        return self.asked[-1]


def server_for(answer: Handler) -> tuple[HydraAuthorizationServer, Admin]:
    admin = Admin(answer)
    client = BesideClient(transport=httpx.MockTransport(admin))
    return HydraAuthorizationServer(ADMIN + "/", client), admin


def query(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}


def test_it_fulfils_every_capability() -> None:
    server, _ = server_for(lambda r: httpx.Response(200))
    assert isinstance(server, AuthorizationServer)
    assert isinstance(server, HandsSignIn)
    assert isinstance(server, KeepsConnections)


async def test_a_token_is_introspected() -> None:
    exp = 1_900_000_000
    server, admin = server_for(
        lambda r: httpx.Response(
            200,
            json={
                "active": True,
                "token_use": "access_token",
                "sub": "usr_1",
                "client_id": "app-1",
                "aud": [],
                "ext": {"mailbox_resources": [MCP]},
                "exp": exp,
                "scope": "mail",
            },
        )
    )
    said = await server.token(SecretStr(TOKEN))
    assert (admin.last.method, admin.last.url.path) == (
        "POST",
        "/admin/oauth2/introspect",
    )
    assert parse_qs(admin.last.content.decode()) == {
        "token": [TOKEN],
        "token_type_hint": ["access_token"],
    }
    assert (said.active, said.user_id, said.app_id) == (True, "usr_1", "app-1")
    assert said.audience == (MCP,)
    assert said.expires_at == datetime.fromtimestamp(exp, UTC)


async def test_an_inactive_token_says_nothing_more() -> None:
    server, _ = server_for(
        lambda r: httpx.Response(200, json={"active": False, "sub": "usr_1"})
    )
    said = await server.token(SecretStr(TOKEN))
    assert said.active is False and said.user_id is None


@pytest.mark.parametrize("use", ["refresh_token", None, "other"])
async def test_only_an_access_token_holds(use: str | None) -> None:
    """Hydra answers a refresh token as active, with the same user, app
    and addresses: it must not act as a bearer."""
    body: dict[str, object] = {
        "active": True,
        "sub": "usr_1",
        "client_id": "app-1",
        "ext": {"mailbox_resources": [MCP]},
    }
    if use is not None:
        body["token_use"] = use
    server, _ = server_for(lambda r: httpx.Response(200, json=body))
    said = await server.token(SecretStr(TOKEN))
    assert said.active is False and said.user_id is None and said.audience == ()


@pytest.mark.parametrize(
    "said",
    [
        {},
        {"aud": [MCP]},
        {"aud": MCP, "ext": {}},
        {"ext": {"mailbox_resources": MCP}},
        {"ext": {"mailbox_resources": [MCP, 1]}},
        {"ext": {"other": [MCP]}},
    ],
)
async def test_a_token_without_addresses_of_ours_is_for_none(
    said: dict[str, object],
) -> None:
    server, _ = server_for(
        lambda r: httpx.Response(
            200,
            json={"active": True, "token_use": "access_token", "sub": "u", **said},
        )
    )
    assert (await server.token(SecretStr(TOKEN))).audience == ()


async def test_a_sign_in_is_read() -> None:
    server, admin = server_for(
        lambda r: httpx.Response(
            200,
            json={
                "challenge": CHALLENGE,
                "client": CLIENT,
                "skip": False,
                "subject": "",
                "requested_access_token_audience": [MCP],
            },
        )
    )
    request = await server.sign_in(CHALLENGE)
    assert admin.last.method == "GET"
    assert admin.last.url.path == "/admin/oauth2/auth/requests/login"
    assert query(admin.last) == {"login_challenge": CHALLENGE}
    assert request.app.id == "app-1" and request.app.name == "An app"
    assert request.app.redirects == ("https://claude.example/back",)
    assert (request.skip, request.user_id, request.resource) == (False, None, (MCP,))


async def test_an_app_without_a_name_or_addresses_is_read() -> None:
    server, _ = server_for(
        lambda r: httpx.Response(
            200, json={"client": {"client_id": "app-2"}, "skip": True, "subject": "u"}
        )
    )
    request = await server.sign_in(CHALLENGE)
    assert (request.app.name, request.app.redirects) == ("", ())
    assert (request.skip, request.user_id) == (True, "u")


@pytest.mark.parametrize(
    ("call", "path", "body"),
    [
        (
            lambda s: s.accept_sign_in(CHALLENGE, "usr_1"),
            "login/accept",
            {"subject": "usr_1", "remember": False},
        ),
        (
            lambda s: s.refuse_sign_in(CHALLENGE, "not allowed"),
            "login/reject",
            {"error": "access_denied", "error_description": "not allowed"},
        ),
        (
            lambda s: s.accept_consent(CHALLENGE, ("mail",), (MCP,)),
            "consent/accept",
            {
                "grant_scope": ["mail"],
                "session": {"access_token": {"mailbox_resources": [MCP]}},
                "remember": True,
                "remember_for": 0,
            },
        ),
        (
            lambda s: s.refuse_consent(CHALLENGE, "the person said no"),
            "consent/reject",
            {"error": "access_denied", "error_description": "the person said no"},
        ),
    ],
)
async def test_an_outcome_is_put_and_the_next_address_read(
    call: Callable[[HydraAuthorizationServer], object], path: str, body: object
) -> None:
    server, admin = server_for(
        lambda r: httpx.Response(200, json={"redirect_to": "https://next.example/"})
    )
    going = await call(server)  # type: ignore[misc]
    assert going == "https://next.example/"
    assert admin.last.method == "PUT"
    assert admin.last.url.path == f"/admin/oauth2/auth/requests/{path}"
    kind = path.split("/")[0]
    assert query(admin.last) == {f"{kind}_challenge": CHALLENGE}
    assert json.loads(admin.last.content) == body


async def test_a_consent_is_read() -> None:
    server, admin = server_for(
        lambda r: httpx.Response(
            200,
            json={
                "client": CLIENT,
                "skip": True,
                "subject": "usr_1",
                "requested_access_token_audience": [MCP],
                "requested_scope": ["mail", "offline_access"],
            },
        )
    )
    request = await server.consent(CHALLENGE)
    assert admin.last.url.path == "/admin/oauth2/auth/requests/consent"
    assert query(admin.last) == {"consent_challenge": CHALLENGE}
    assert (request.user_id, request.skip) == ("usr_1", True)
    assert request.scopes == ("mail", "offline_access")


OTHER = "https://mcp-two.example.org/mcp"
ASKED = "https://hydra.example/oauth2/auth?client_id=app-1&state=s"


def consent_asking(request_url: object, audience: object = None) -> Handler:
    body: dict[str, object] = {"client": CLIENT, "subject": "usr_1"}
    if request_url is not None:
        body["request_url"] = request_url
    if audience is not None:
        body["requested_access_token_audience"] = audience
    return lambda r: httpx.Response(200, json=body)


@pytest.mark.parametrize(
    ("request_url", "audience", "resource"),
    [
        (f"{ASKED}&resource={MCP}", None, (MCP,)),
        (f"{ASKED}&resource={MCP}&resource={OTHER}", None, (MCP, OTHER)),
        (ASKED, None, ()),
        (None, None, ()),
        ("http://[::1/oauth2/auth?resource=x", None, ()),
        (f"{ASKED}&resource={OTHER}&resource={MCP}", [MCP], (MCP, OTHER)),
        (f"{ASKED}&resource=&resource={MCP}", [], (MCP,)),
    ],
)
async def test_the_addresses_asked_are_read_from_the_request(
    request_url: str | None, audience: list[str] | None, resource: tuple[str, ...]
) -> None:
    server, _ = server_for(consent_asking(request_url, audience))
    assert (await server.consent(CHALLENGE)).resource == resource
    assert (await server.sign_in(CHALLENGE)).resource == resource


async def test_the_addresses_asked_are_bounded() -> None:
    many = "&".join(f"resource=https://mcp.example.org/{n}" for n in range(12))
    long = "https://mcp.example.org/" + "x" * 2048
    server, _ = server_for(consent_asking(f"{ASKED}&resource={long}&{many}"))
    resource = (await server.consent(CHALLENGE)).resource
    assert resource == tuple(f"https://mcp.example.org/{n}" for n in range(8))


async def test_a_request_of_another_form_is_an_error_without_its_address() -> None:
    server, _ = server_for(consent_asking(["not", "text"]))
    with pytest.raises(ConnectError) as raised:
        await server.consent(CHALLENGE)
    assert "oauth2" not in str(raised.value)


async def test_a_consent_without_a_user_is_refused() -> None:
    server, admin = server_for(
        lambda r: httpx.Response(200, json={"client": CLIENT, "subject": ""})
    )
    with pytest.raises(ConnectError):
        await server.consent(CHALLENGE)
    # The request was read, and nothing was accepted.
    assert [r.method for r in admin.asked] == ["GET"]
    assert admin.last.url.path == "/admin/oauth2/auth/requests/consent"
    assert query(admin.last) == {"consent_challenge": CHALLENGE}


@pytest.mark.parametrize("status", [400, 404, 409, 410])
async def test_a_challenge_unknown_or_used_is_not_found(status: int) -> None:
    server, _ = server_for(
        lambda r: httpx.Response(
            status, json={"error": "gone", "redirect_to": "https://x.example/"}
        )
    )
    with pytest.raises(NotFoundError) as raised:
        await server.sign_in(CHALLENGE)
    assert CHALLENGE not in str(raised.value)
    with pytest.raises(NotFoundError):
        await server.accept_consent(CHALLENGE, (), ())


async def test_the_connections_are_read_page_by_page() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        page = query(request).get("page_token")
        session = {
            "consent_request": {"client": {**CLIENT, "client_id": page or "app-1"}},
            "handled_at": "2026-12-18T10:00:00Z",
            "grant_scope": ["mail"],
        }
        later = f"<{ADMIN}/admin/oauth2/auth/sessions/consent?page_token=app-2>"
        headers = {"link": f'{later}; rel="next"'} if page is None else {}
        return httpx.Response(200, json=[session], headers=headers)

    server, admin = server_for(answer)
    listed = await server.connections("usr_1")
    assert [c.app.id for c in listed] == ["app-1", "app-2"]
    assert listed[0].since == datetime(2026, 12, 18, 10, tzinfo=UTC)
    first = query(admin.asked[0])
    assert (admin.asked[0].url.path, first["subject"]) == (
        "/admin/oauth2/auth/sessions/consent",
        "usr_1",
    )
    assert query(admin.asked[1])["page_token"] == "app-2"


async def test_a_list_that_never_ends_is_refused() -> None:
    link = f'<{ADMIN}/x?page_token=more>; rel="next"'
    server, admin = server_for(
        lambda r: httpx.Response(200, json=[], headers={"link": link})
    )
    with pytest.raises(ConnectError):
        await server.connections("usr_1")
    assert len(admin.asked) == MOST_PAGES


async def test_pages_of_large_consents_are_read_whole() -> None:
    """A page of 100 consents of 2,500 bytes each stays under the bound
    of an answer, and the list is read across the pages."""
    padding = "x" * 2_300

    def answer(request: httpx.Request) -> httpx.Response:
        assert query(request)["page_size"] == str(PAGE_SIZE)
        page = int(query(request).get("page_token", "0"))
        sessions = [
            {
                "consent_request": {
                    "client": {
                        **CLIENT,
                        "client_id": f"app-{page}-{n}",
                        "client_uri": f"https://claude.example/{padding}",
                    },
                    "request_url": padding,
                },
                "handled_at": "2026-12-18T10:00:00Z",
            }
            for n in range(PAGE_SIZE)
        ]
        later = f"<{ADMIN}/admin/oauth2/auth/sessions/consent?page_token={page + 1}>"
        headers = {"link": f'{later}; rel="next"'} if page < 2 else {}
        return httpx.Response(200, json=sessions, headers=headers)

    server, admin = server_for(answer)
    listed = await server.connections("usr_1")
    assert len(listed) == 3 * PAGE_SIZE
    assert len(admin.asked) == 3
    assert PAGE_SIZE * MOST_PAGES >= 10_000


async def test_a_connection_is_ended_one_or_all() -> None:
    server, admin = server_for(lambda r: httpx.Response(204))
    await server.end("usr_1", "app-1")
    assert admin.last.method == "DELETE"
    assert query(admin.last) == {"subject": "usr_1", "client": "app-1"}
    await server.end_all("usr_1")
    assert query(admin.last) == {"subject": "usr_1", "all": "true"}


async def test_nothing_to_end_is_no_error() -> None:
    server, _ = server_for(lambda r: httpx.Response(404))
    await server.end("usr_1", "app-1")


async def test_ready_asks_the_health_of_the_server() -> None:
    server, admin = server_for(lambda r: httpx.Response(200, json={"status": "ok"}))
    assert await server.ready()
    assert admin.last.url.path == "/health/ready"
    down, _ = server_for(lambda r: httpx.Response(503))
    assert not await down.ready()


def refuse(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


async def test_a_server_away_is_unavailable() -> None:
    server, _ = server_for(refuse)
    with pytest.raises(ConnectUnavailableError):
        await server.token(SecretStr(TOKEN))
    assert not await server.ready()


@pytest.mark.parametrize("status", [429, 502, 503, 504])
async def test_a_busy_server_is_unavailable(status: int) -> None:
    server, _ = server_for(
        lambda r: httpx.Response(status, headers={"retry-after": "12"})
    )
    with pytest.raises(ConnectUnavailableError) as raised:
        await server.token(SecretStr(TOKEN))
    assert raised.value.retry_after == 12


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={"something": "else"}),
        httpx.Response(401, json={"error": "secret detail " + TOKEN}),
        httpx.Response(200, json={"active": "maybe"}),
    ],
)
async def test_an_answer_of_another_form_is_an_error_without_its_text(
    answer: httpx.Response,
) -> None:
    server, _ = server_for(lambda r: answer)
    with pytest.raises(ConnectError) as raised:
        await server.token(SecretStr(TOKEN))
    assert not isinstance(raised.value, ConnectUnavailableError)
    assert "secret detail" not in str(raised.value)
    assert TOKEN not in str(raised.value)


async def test_a_busy_server_without_retry_after_is_asked_in_30_seconds() -> None:
    server, _ = server_for(lambda r: httpx.Response(503))
    with pytest.raises(ConnectUnavailableError) as raised:
        await server.token(SecretStr(TOKEN))
    assert raised.value.retry_after == 30


async def test_an_answer_that_cannot_be_read_is_no_outage() -> None:
    """An answer past the bound of bytes: the server cannot be called,
    and the text names no host."""
    admin = Admin(lambda r: httpx.Response(200, content=b"x" * 100))
    client = BesideClient(transport=httpx.MockTransport(admin), max_bytes=10)
    server = HydraAuthorizationServer(ADMIN + "/", client)
    with pytest.raises(ConnectError) as raised:
        await server.token(SecretStr(TOKEN))
    assert not isinstance(raised.value, ConnectUnavailableError)
    assert str(raised.value) == "the authorization server cannot be called"
    assert urlsplit(ADMIN).hostname not in str(raised.value)


async def test_connections_that_are_no_list_are_refused() -> None:
    server, _ = server_for(lambda r: httpx.Response(200, json={"a": 1}))
    with pytest.raises(ConnectError) as raised:
        await server.connections("usr_1")
    assert "no list" in str(raised.value)


async def test_close_closes_the_client() -> None:
    server, _ = server_for(lambda r: httpx.Response(200))
    await server.close()
