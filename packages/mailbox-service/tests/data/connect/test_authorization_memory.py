"""The authorization server in memory, each capability of the seam."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.connect import (
    AuthorizationServer,
    HandsSignIn,
    KeepsApps,
    KeepsConnections,
    MemoryAuthorizationServer,
)
from benethos_mailbox_service.errors import ConnectUnavailableError, NotFoundError

MCP = "https://mcp.example.org/mcp"
BACK = "https://claude.example/back"


@pytest.fixture
def server() -> MemoryAuthorizationServer:
    found = MemoryAuthorizationServer()
    found.register("An app", (BACK,), app_id="app-1")
    return found


def test_it_fulfils_every_capability(server: MemoryAuthorizationServer) -> None:
    assert isinstance(server, AuthorizationServer)
    assert isinstance(server, HandsSignIn)
    assert isinstance(server, KeepsConnections)
    assert isinstance(server, KeepsApps)


async def test_a_token_holds_while_its_connection_does(
    server: MemoryAuthorizationServer,
) -> None:
    consent = server.start_consent("app-1", "usr_1", (MCP,))
    await server.accept_consent(consent, ("mail",), (MCP,))
    token = server.issue("usr_1", "app-1", (MCP,))
    said = await server.token(token)
    assert (said.active, said.user_id, said.app_id) == (True, "usr_1", "app-1")
    assert said.audience == (MCP,)
    await server.end("usr_1", "app-1")
    assert not (await server.token(token)).active


async def test_an_unknown_or_expired_token_does_not_hold(
    server: MemoryAuthorizationServer,
) -> None:
    consent = server.start_consent("app-1", "usr_1")
    await server.accept_consent(consent, (), (MCP,))
    expired = server.issue("usr_1", "app-1", (MCP,), lifetime=timedelta(0))
    assert not (await server.token(expired)).active
    assert not (await server.token(SecretStr("unknown"))).active


async def test_a_sign_in_is_handed_over_once(
    server: MemoryAuthorizationServer,
) -> None:
    challenge = server.start_sign_in("app-1", (MCP,))
    request = await server.sign_in(challenge)
    assert (request.app.id, request.skip, request.resource) == ("app-1", False, (MCP,))
    going = await server.accept_sign_in(challenge, "usr_1")
    assert "consent_challenge=" in going
    with pytest.raises(NotFoundError):
        await server.sign_in(challenge)
    with pytest.raises(NotFoundError):
        await server.accept_sign_in(challenge, "usr_1")


async def test_a_refusal_tells_the_server_why(
    server: MemoryAuthorizationServer,
) -> None:
    challenge = server.start_sign_in("app-1")
    going = await server.refuse_sign_in(challenge, "not allowed")
    assert going.startswith(BACK) and "error=access_denied" in going
    consent = server.start_consent("app-1", "usr_1")
    await server.refuse_consent(consent, "the person said no")
    assert server.refused == ["not allowed", "the person said no"]
    assert await server.connections("usr_1") == []


async def test_a_consent_given_before_is_skipped(
    server: MemoryAuthorizationServer,
) -> None:
    first = server.start_consent("app-1", "usr_1")
    assert not (await server.consent(first)).skip
    await server.accept_consent(first, ("mail",), (MCP,))
    again = server.start_consent("app-1", "usr_1")
    assert (await server.consent(again)).skip
    assert server.accepted == [("usr_1", "app-1", (MCP,))]


async def test_the_connections_of_a_user_are_listed_and_ended(
    server: MemoryAuthorizationServer,
) -> None:
    server.register("Another", (BACK,), app_id="app-2")
    for app_id in ("app-1", "app-2"):
        await server.accept_consent(server.start_consent(app_id, "usr_1"), (), ())
    await server.accept_consent(server.start_consent("app-1", "usr_2"), (), ())
    listed = await server.connections("usr_1")
    assert [c.app.id for c in listed] == ["app-1", "app-2"]
    assert all(c.since is not None for c in listed)
    await server.end_all("usr_1")
    assert await server.connections("usr_1") == []
    assert [c.app.id for c in await server.connections("usr_2")] == ["app-1"]
    await server.end("usr_1", "app-9")


async def test_the_apps_are_listed_with_their_dates_and_removed(
    server: MemoryAuthorizationServer,
) -> None:
    then = datetime(2026, 12, 1, tzinfo=UTC)
    server.register("Another", (BACK,), app_id="app-2", registered_at=then)
    await server.accept_consent(server.start_consent("app-2", "usr_1"), (), ())
    token = server.issue("usr_1", "app-2", (MCP,))
    listed = await server.apps()
    assert [a.id for a in listed] == ["app-1", "app-2"]
    assert listed[0].registered_at is not None
    assert listed[1].registered_at == then

    await server.remove_app("app-2")
    await server.remove_app("app-2")

    assert [a.id for a in await server.apps()] == ["app-1"]
    assert server.removed == ["app-2"]
    assert await server.connections("usr_1") == []
    assert not (await server.token(token)).active


async def test_a_server_away_answers_nothing(
    server: MemoryAuthorizationServer,
) -> None:
    server.away = True
    assert not await server.ready()
    with pytest.raises(ConnectUnavailableError) as raised:
        await server.token(SecretStr("any"))
    assert raised.value.retry_after > 0
    with pytest.raises(ConnectUnavailableError):
        await server.connections("usr_1")
