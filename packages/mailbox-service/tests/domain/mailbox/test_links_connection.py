"""A link to an attachment made by a connected app (CONCEPT 7.9): it
belongs to the user and the app of the connection, holds while that
user could make the connection now, and is refused with the one 404
of every link otherwise."""

from __future__ import annotations

import asyncio

import pytest

from benethos_mailbox_common.values import secret
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.storage import InMemoryLinkRepository
from benethos_mailbox_service.domain.rights import CONNECTION

from ...conftest import ADMIN
from .links_helpers import PDF, Linked, linked

GONE = {"error": {"code": "not_found", "message": "no such link"}}
MCP = "https://mcp.example.org/mcp"


def connecting(
    *, second_factor: bool = False, server: MemoryAuthorizationServer | None = None
) -> Linked:
    """The service of the links, with a user who could connect an app,
    and ``server`` the authorization server, none by default."""
    link = linked(
        connect_resources=[MCP],
        connect_second_factor=second_factor,
        authorization=server,
    )
    link.services.users.update_user(ADMIN, link.user_id, ui_sign_in=True)
    link.services.auth.passwords.keep(link.user_id, "hashed", must_change=False)
    return link


def shared(link: Linked, app_id: str = "app-1") -> str:
    """The secret of a link the app ``app_id`` made for the user."""
    access = link.services.auth.connected.access(link.user_id, CONNECTION + app_id)
    assert access is not None
    made = asyncio.run(
        link.services.links.share(access, link.account_id, "m0", "att_0")
    )
    return made.secret


def test_a_connection_makes_a_link_of_its_user_and_app() -> None:
    link = connecting()
    plain = shared(link)
    store = link.services.repositories.links
    assert isinstance(store, InMemoryLinkRepository)
    stored = store.find(secret.digest(plain))
    assert stored is not None
    assert (stored.token_id, stored.user_id, stored.connection) == (
        None,
        link.user_id,
        "app-1",
    )


def test_the_link_of_a_connection_hands_out_the_attachment_once() -> None:
    link = connecting()
    plain = shared(link)
    answer = link.fetch(plain)
    assert answer.status_code == 200
    assert answer.content == PDF
    assert link.fetch(plain).json() == GONE


def test_a_disabled_user_ends_the_links_of_its_connections() -> None:
    link = connecting()
    plain = shared(link)
    link.services.users.update_user(ADMIN, link.user_id, disabled=True)
    assert link.fetch(plain).json() == GONE


def test_a_user_who_may_no_longer_sign_in_ends_them() -> None:
    link = connecting()
    plain = shared(link)
    link.services.users.update_user(ADMIN, link.user_id, ui_sign_in=False)
    assert link.fetch(plain).json() == GONE


def test_a_user_who_lost_the_second_factor_ends_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    link = connecting(second_factor=True)
    factors = link.services.auth.factors
    assert factors is not None
    monkeypatch.setattr(factors, "has", lambda _: True)
    plain = shared(link)
    monkeypatch.setattr(factors, "has", lambda _: False)
    assert link.fetch(plain).json() == GONE


def test_the_rights_of_the_user_are_asked_as_for_a_token() -> None:
    link = connecting()
    plain = shared(link)
    link.grant()
    assert link.fetch(plain).json() == GONE


def at_the_server() -> tuple[MemoryAuthorizationServer, Linked]:
    """A server that keeps connections, and the user connected to app-1."""
    server = MemoryAuthorizationServer()
    link = connecting(server=server)
    server.register("Reader app", ("https://claude.example/back",), "app-1")
    consent = server.start_consent("app-1", link.user_id)
    asyncio.run(server.accept_consent(consent, ("mail",), (MCP,)))
    return server, link


def test_a_link_of_a_connection_still_there_holds() -> None:
    _, link = at_the_server()
    assert link.fetch(shared(link)).status_code == 200


def test_a_connection_ended_in_the_service_ends_its_links() -> None:
    _, link = at_the_server()
    plain = shared(link)
    asyncio.run(link.services.connections.end_connection(ADMIN, link.user_id, "app-1"))
    assert link.fetch(plain).json() == GONE


def test_a_connection_ended_at_the_server_alone_ends_its_links() -> None:
    server, link = at_the_server()
    plain = shared(link)
    asyncio.run(server.end(link.user_id, "app-1"))
    assert link.fetch(plain).json() == GONE


def test_the_server_away_keeps_the_link_and_counts_nothing() -> None:
    server, link = at_the_server()
    plain = shared(link)
    server.away = True
    for _ in range(12):
        answer = link.fetch(plain)
        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == "service_unavailable"
        assert int(answer.headers["Retry-After"]) > 0
    assert not link.services.auth.lockouts.is_locked_out("testclient")
    server.away = False
    assert link.fetch(plain).status_code == 200


def test_another_app_of_the_user_does_not_hold_the_link() -> None:
    server, link = at_the_server()
    plain = shared(link, "app-2")
    assert link.fetch(plain).json() == GONE
    assert server.asked > 0


def test_the_audit_names_the_connection_on_the_share_and_the_fetch() -> None:
    link = connecting()
    link.fetch(shared(link))
    records = link.services.audit.list_activity(ADMIN, limit=50).items
    named = {
        r.activity: r.credential
        for r in records
        if r.activity in ("mailbox.link_shared", "mailbox.link_used")
    }
    assert named == {
        "mailbox.link_shared": CONNECTION + "app-1",
        "mailbox.link_used": CONNECTION + "app-1",
    }
