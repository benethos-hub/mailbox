"""The connected apps of a user, listed and ended: one's own without a
right, another's with the right and holding every right that user has.
An end refuses the token at once and cancels what the connection left
in the outbox. A deleted user's connections end with it, also while the
authorization server is away."""

from __future__ import annotations

from typing import Any

import pytest

from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import Grant, User
from benethos_mailbox_service.data.storage import (
    InMemoryPasswordRepository,
    InMemoryRoleRepository,
    InMemoryTokenRepository,
    InMemoryUserRepository,
)
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.activity.base import Activity
from benethos_mailbox_service.domain.activity.catalogue.connect import (
    ConnectionEnded,
    ConnectionsGone,
)
from benethos_mailbox_service.domain.auth import (
    AuthService,
    ConnectionRefusedError,
    ConnectionTokens,
    Passwords,
    SignInThrottle,
)
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.users import ConnectionService, UserRules
from benethos_mailbox_service.errors import ForbiddenError, NotFoundError

from ...clocks import Clock
from ...conftest import CHEAP

MCP = "https://mcp.example.org/mcp"
READ = Grant(accounts=["acc_a"], allow=["mail.read"])


class Kept(ActivityLog):
    """The activity log, keeping what was recorded."""

    def __init__(self) -> None:
        super().__init__()
        self.kept: list[Activity] = []

    def record(self, activity: Any) -> Any:
        self.kept.append(activity)
        return super().record(activity)


class Factors:
    def has(self, user_id: str) -> bool:
        return True


class Setup:
    def __init__(self, clock: Clock) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("An app", ("https://claude.example/back",), "app-1")
        self.server.register("Another", ("https://chat.example/back",), "app-2")
        self.users = InMemoryUserRepository()
        self.users.save(User(id="usr_1", name="owner", grants=[READ], ui_sign_in=True))
        self.users.save(User(id="usr_admin", name="admin"))
        passwords = Passwords(InMemoryPasswordRepository(), CHEAP)
        passwords.keep("usr_1", "hashed", must_change=False)
        self.tokens = ConnectionTokens(self.server, lambda: (MCP,), clock=clock)
        self.auth = AuthService(
            self.users,
            InMemoryRoleRepository(),
            InMemoryTokenRepository(),
            passwords,
            clock=clock,
            throttle=SignInThrottle(10, clock=clock),
            factors=Factors(),  # type: ignore[arg-type]
            connections=self.tokens,
        )
        self.activity = Kept()
        self.cancelled: list[tuple[str, str | None]] = []
        # How many sends each cancel finds waiting.
        self.waiting = 2
        self.service = ConnectionService(
            self.server,
            self.tokens,
            self.users,
            UserRules(self.users, InMemoryRoleRepository()),
            self.activity,
            self._cancel,
        )

    def _cancel(self, user_id: str, through: str | None) -> int:
        self.cancelled.append((user_id, through))
        return self.waiting

    async def connect(self, app_id: str = "app-1") -> str:
        consent = self.server.start_consent(app_id, "usr_1")
        await self.server.accept_consent(consent, ("mail",), (MCP,))
        return self.server.issue("usr_1", app_id, (MCP,)).get_secret_value()


@pytest.fixture
def setup(clock: Clock) -> Setup:
    return Setup(clock)


def owner() -> Access:
    return Access("usr_1", "owner", [READ])


def manager(*service: str, grants: tuple[Grant, ...] = (READ,)) -> Access:
    return Access("usr_m", "manager", list(grants), service=list(service))


async def test_a_user_lists_its_own_connections_without_a_right(
    setup: Setup,
) -> None:
    await setup.connect()
    await setup.connect("app-2")
    found = await setup.service.list_connections(owner(), "usr_1")
    assert [(c.app.id, c.app.name) for c in found] == [
        ("app-1", "An app"),
        ("app-2", "Another"),
    ]
    assert all(c.since is not None for c in found)


async def test_the_name_an_app_gave_itself_is_shown_cleaned(setup: Setup) -> None:
    setup.server.register("Bad\x1b[31m name", ("https://x.example/b",), "app-3")
    await setup.connect("app-3")
    found = await setup.service.list_connections(owner(), "usr_1")
    assert found[0].app.name == "Bad[31m name"


async def test_another_users_connections_need_the_right(setup: Setup) -> None:
    await setup.connect()
    with pytest.raises(ForbiddenError):
        await setup.service.list_connections(manager(), "usr_1")
    found = await setup.service.list_connections(manager("users.read"), "usr_1")
    assert [c.app.id for c in found] == ["app-1"]


async def test_another_users_connections_need_covering_that_user(
    setup: Setup,
) -> None:
    await setup.connect()
    lacking = manager("users.manage", grants=())
    with pytest.raises(ForbiddenError):
        await setup.service.list_connections(lacking, "usr_1")
    with pytest.raises(ForbiddenError):
        await setup.service.end_connection(lacking, "usr_1", "app-1")
    assert await setup.server.connections("usr_1")


async def test_reading_users_does_not_end_their_connections(setup: Setup) -> None:
    await setup.connect()
    with pytest.raises(ForbiddenError):
        await setup.service.end_connection(manager("users.read"), "usr_1", "app-1")
    await setup.service.end_connection(manager("users.manage"), "usr_1", "app-1")
    assert await setup.server.connections("usr_1") == []


async def test_an_end_refuses_the_token_at_once(setup: Setup) -> None:
    token = await setup.connect()
    await setup.auth.connected.authenticate(token)
    await setup.service.end_connection(owner(), "usr_1", "app-1")
    # Without the forgetting, the answer kept 30 seconds would still hold.
    with pytest.raises(ConnectionRefusedError):
        await setup.auth.connected.authenticate(token)


async def test_an_end_cancels_the_sends_of_that_connection(setup: Setup) -> None:
    await setup.connect()
    await setup.connect("app-2")
    await setup.service.end_connection(owner(), "usr_1", "app-1")
    assert setup.cancelled == [("usr_1", "connect:app-1")]
    assert [c.app.id for c in await setup.server.connections("usr_1")] == ["app-2"]
    [ended] = setup.activity.kept
    assert isinstance(ended, ConnectionEnded)
    assert (ended.app_id, ended.user.id, ended.sends) == ("app-1", "usr_1", 2)
    assert ended.audited
    assert ended.says() == (
        "ended the connection of app An app (app-1) of owner (usr_1), "
        "cancelled 2 sends in the outbox"
    )


async def test_an_app_not_connected_is_not_there(setup: Setup) -> None:
    with pytest.raises(NotFoundError):
        await setup.service.end_connection(owner(), "usr_1", "app-1")
    assert setup.cancelled == []


def without_a_server(setup: Setup) -> ConnectionService:
    return ConnectionService(
        None,
        None,
        setup.users,
        UserRules(setup.users, InMemoryRoleRepository()),
        setup.activity,
        setup._cancel,
    )


async def test_without_a_server_there_are_no_connections(setup: Setup) -> None:
    service = without_a_server(setup)
    assert not service.offered
    with pytest.raises(NotFoundError):
        await service.list_connections(owner(), "usr_1")
    with pytest.raises(NotFoundError):
        await service.end_connection(owner(), "usr_1", "app-1")


async def test_without_a_server_the_right_is_still_asked_first(setup: Setup) -> None:
    service = without_a_server(setup)
    with pytest.raises(ForbiddenError):
        await service.list_connections(manager(), "usr_1")
    with pytest.raises(ForbiddenError):
        await service.end_connection(manager("users.read"), "usr_1", "app-1")
    with pytest.raises(NotFoundError):
        await service.list_connections(manager("users.read"), "usr_1")
    with pytest.raises(NotFoundError):
        await service.end_connection(manager("users.manage"), "usr_1", "app-1")


async def test_a_deleted_users_connections_end_with_it(setup: Setup) -> None:
    token = await setup.connect()
    await setup.connect("app-2")
    await setup.auth.connected.authenticate(token)
    user = setup.users.get("usr_1")
    await setup.service.user_deleted(manager("users.manage"), user)
    assert await setup.server.connections("usr_1") == []
    assert setup.cancelled == [("usr_1", None)]
    [gone] = setup.activity.kept
    assert isinstance(gone, ConnectionsGone)
    assert (gone.apps, gone.sends) == (2, 2)
    assert gone.says() == (
        "ended 2 connections of deleted owner (usr_1), cancelled 2 sends in the outbox"
    )


async def test_a_server_away_does_not_hold_the_deletion_up(setup: Setup) -> None:
    await setup.connect()
    setup.server.away = True
    await setup.service.user_deleted(manager("users.manage"), setup.users.get("usr_1"))
    assert setup.cancelled == [("usr_1", None)]
    [gone] = setup.activity.kept
    assert isinstance(gone, ConnectionsGone)
    assert gone.apps is None
    assert "while the authorization server was away" in gone.says()


async def test_a_deleted_user_without_connections_records_nothing(
    setup: Setup,
) -> None:
    setup.waiting = 0
    await setup.service.user_deleted(manager("users.manage"), setup.users.get("usr_1"))
    assert setup.activity.kept == []
