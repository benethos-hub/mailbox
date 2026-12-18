"""A link to an attachment made by a connected app (CONCEPT 7.9): it
belongs to the user and the app of the connection, holds while that
user could make the connection now, and is refused with the one 404
of every link otherwise."""

from __future__ import annotations

import asyncio

import pytest

from benethos_mailbox_common.values import secret
from benethos_mailbox_service.data.storage import InMemoryLinkRepository
from benethos_mailbox_service.domain.rights import CONNECTION

from ...conftest import ADMIN
from .links_helpers import PDF, Linked, linked

GONE = {"error": {"code": "not_found", "message": "no such link"}}
MCP = "https://mcp.example.org/mcp"


def connecting(*, second_factor: bool = False) -> Linked:
    """The service of the links, with a user who could connect an app."""
    link = linked(connect_resources=[MCP], connect_second_factor=second_factor)
    link.services.users.update_user(ADMIN, link.user_id, ui_sign_in=True)
    link.services.auth.passwords.keep(link.user_id, "hashed", must_change=False)
    return link


def shared(link: Linked, app_id: str = "app-1") -> str:
    """The secret of a link the app ``app_id`` made for the user."""
    access = link.services.auth.connection_access(link.user_id, CONNECTION + app_id)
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
    auth = link.services.auth
    monkeypatch.setattr(auth, "has_second_factor", lambda _: True)
    plain = shared(link)
    monkeypatch.setattr(auth, "has_second_factor", lambda _: False)
    assert link.fetch(plain).json() == GONE


def test_the_rights_of_the_user_are_asked_as_for_a_token() -> None:
    link = connecting()
    plain = shared(link)
    link.grant()
    assert link.fetch(plain).json() == GONE
