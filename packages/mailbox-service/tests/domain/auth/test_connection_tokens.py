"""The token of a connection: asked for at the authorization server,
kept 30 seconds when it holds, refused and counted as a wrong API token
is, and its user's rights as long as the user could connect now."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import AppConnection, ConnectToken, User
from benethos_mailbox_service.data.storage import (
    InMemoryPasswordRepository,
    InMemoryRoleRepository,
    InMemoryTokenRepository,
    InMemoryUserRepository,
)
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.activity.base import Activity
from benethos_mailbox_service.domain.activity.catalogue.auth import (
    LockoutEnded,
    SourceLockedOut,
)
from benethos_mailbox_service.domain.auth import (
    AuthService,
    ConnectionRefusedError,
    ConnectionTokens,
    Passwords,
    SignInThrottle,
)
from benethos_mailbox_service.domain.auth.connections import (
    DOES_NOT_HOLD,
    MAY_NOT_CONNECT,
    OTHER_ADDRESS,
    REFUSED,
)
from benethos_mailbox_service.errors import (
    ConnectError,
    ConnectUnavailableError,
    RateLimitedError,
    UnauthorizedError,
)

from ...clocks import Clock
from ...conftest import CHEAP

MCP = "https://mcp.example.org/mcp"
SOURCE = "203.0.113.7"


class Factors:
    """The second factors of users: who has a device."""

    def __init__(self) -> None:
        self.held: set[str] = set()

    def has(self, user_id: str) -> bool:
        return user_id in self.held


class Setup:
    def __init__(
        self,
        clock: Clock,
        *,
        second_factor: bool = True,
        activity: ActivityLog | None = None,
    ) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("An app", ("https://claude.example/back",), "app-1")
        self.users = InMemoryUserRepository()
        self.users.save(
            User(
                id="usr_1",
                name="reader",
                service=["users.read"],
                ui_sign_in=True,
            )
        )
        # Another user, so that one gone leaves the service set up.
        self.users.save(User(id="usr_admin", name="admin"))
        self.passwords = Passwords(InMemoryPasswordRepository(), CHEAP)
        self.passwords.keep("usr_1", "hashed", must_change=False)
        self.factors = Factors()
        self.factors.held.add("usr_1")
        self.tokens = ConnectionTokens(self.server, lambda: (MCP,), clock=clock)
        self.auth = AuthService(
            self.users,
            InMemoryRoleRepository(),
            InMemoryTokenRepository(),
            self.passwords,
            activity=activity,
            clock=clock,
            throttle=SignInThrottle(10, clock=clock),
            factors=self.factors,  # type: ignore[arg-type]
            connections=self.tokens,
            connect_second_factor=lambda: second_factor,
        )

    async def connected(self, audience: tuple[str, ...] = (MCP,)) -> str:
        consent = self.server.start_consent("app-1", "usr_1")
        await self.server.accept_consent(consent, ("mail",), audience)
        return self.server.issue("usr_1", "app-1", audience).get_secret_value()


@pytest.fixture
def setup(clock: Clock) -> Setup:
    return Setup(clock)


async def test_a_token_of_a_connection_carries_its_users_rights(
    setup: Setup,
) -> None:
    token = await setup.connected()
    access = await setup.auth.connected.authenticate(token, source=SOURCE)
    assert access.user_id == "usr_1"
    assert access.allows("list_users")
    assert access.connection == "app-1"
    assert access.credential_id == "connect:app-1"
    assert access.credential_name == "An app"


async def test_a_token_that_does_not_hold_is_refused_as_a_wrong_token(
    setup: Setup,
) -> None:
    with pytest.raises(ConnectionRefusedError) as refused:
        await setup.auth.connected.authenticate("not-a-token", source=SOURCE)
    assert (refused.value.reason, str(refused.value)) == (DOES_NOT_HOLD, REFUSED)


async def test_a_token_for_another_address_is_refused(setup: Setup) -> None:
    token = await setup.connected(("https://other.example/mcp",))
    with pytest.raises(ConnectionRefusedError) as refused:
        await setup.auth.connected.authenticate(token)
    assert (refused.value.reason, refused.value.app_id) == (OTHER_ADDRESS, "app-1")


@pytest.mark.parametrize(
    "change",
    ["gone", "disabled", "api only", "no password", "no second factor"],
)
async def test_a_token_whose_user_may_not_connect_is_refused(
    setup: Setup, change: str
) -> None:
    token = await setup.connected()
    user = setup.users.get("usr_1")
    if change == "gone":
        setup.users.delete("usr_1")
    elif change == "disabled":
        setup.users.save(user.model_copy(update={"disabled": True}))
    elif change == "api only":
        setup.users.save(user.model_copy(update={"ui_sign_in": False}))
    elif change == "no password":
        setup.passwords.delete("usr_1")
    else:
        setup.factors.held.clear()
    with pytest.raises(ConnectionRefusedError) as refused:
        await setup.auth.connected.authenticate(token)
    assert refused.value.reason == MAY_NOT_CONNECT


def test_a_disabled_user_is_named_so_by_the_one_rule(setup: Setup) -> None:
    user = setup.users.get("usr_1").model_copy(update={"disabled": True})
    assert setup.auth.connected.refusal(user) == "the user is disabled"


async def test_without_the_setting_no_second_factor_is_needed(clock: Clock) -> None:
    setup = Setup(clock, second_factor=False)
    setup.factors.held.clear()
    token = await setup.connected()
    assert (await setup.auth.connected.authenticate(token)).user_id == "usr_1"


async def test_a_token_that_holds_is_kept_thirty_seconds(
    setup: Setup, clock: Clock
) -> None:
    token = await setup.connected()
    await setup.auth.connected.authenticate(token)
    asked = setup.server.asked
    clock.tick(seconds=29)
    await setup.auth.connected.authenticate(token)
    assert setup.server.asked == asked
    clock.tick(seconds=2)
    await setup.auth.connected.authenticate(token)
    assert setup.server.asked > asked


async def test_a_connection_ended_and_forgotten_is_refused_at_once(
    setup: Setup,
) -> None:
    token = await setup.connected()
    await setup.auth.connected.authenticate(token)
    await setup.server.end("usr_1", "app-1")
    setup.tokens.forget("usr_1", "app-1")
    with pytest.raises(ConnectionRefusedError):
        await setup.auth.connected.authenticate(token)


class Holding(MemoryAuthorizationServer):
    """Lists the connections only once ``go`` is set, so a check stays
    in flight while a connection ends."""

    def __init__(self) -> None:
        super().__init__()
        self.go = asyncio.Event()
        self.listing = asyncio.Event()

    async def connections(self, user_id: str) -> list[AppConnection]:
        self.listing.set()
        await self.go.wait()
        return await super().connections(user_id)


async def test_a_check_in_flight_keeps_no_token_of_a_connection_ended(
    clock: Clock,
) -> None:
    server = Holding()
    server.register("An app", ("https://claude.example/back",), "app-1")
    consent = server.start_consent("app-1", "usr_1")
    await server.accept_consent(consent, ("mail",), (MCP,))
    token = server.issue("usr_1", "app-1", (MCP,)).get_secret_value()
    tokens = ConnectionTokens(server, lambda: (MCP,), clock=clock)
    in_flight = asyncio.create_task(tokens.checked(token))
    await server.listing.wait()
    await server.end("usr_1", "app-1")
    tokens.forget("usr_1", "app-1")
    server.go.set()
    # The check began before the end and answers for its own call.
    assert (await in_flight).user_id == "usr_1"
    asked = server.asked
    with pytest.raises(ConnectionRefusedError):
        await tokens.checked(token)
    assert server.asked > asked


class Expiring(MemoryAuthorizationServer):
    """Says every token holds for ten seconds more by the test's clock."""

    def __init__(self, clock: Clock) -> None:
        super().__init__()
        self.clock = clock

    async def token(self, token: SecretStr) -> ConnectToken:
        said = await super().token(token)
        if not said.active:
            return said
        return said.model_copy(
            update={"expires_at": self.clock() + timedelta(seconds=10)}
        )


async def test_a_token_near_its_expiry_is_kept_no_longer_than_it_holds(
    clock: Clock,
) -> None:
    """An end at the server alone shows within 30 seconds at most, and
    sooner for a token near its expiry."""
    server = Expiring(clock)
    server.register("An app", ("https://claude.example/back",), "app-1")
    consent = server.start_consent("app-1", "usr_1")
    await server.accept_consent(consent, ("mail",), (MCP,))
    token = server.issue("usr_1", "app-1", (MCP,)).get_secret_value()
    tokens = ConnectionTokens(server, lambda: (MCP,), clock=clock)
    await tokens.checked(token)
    await server.end("usr_1", "app-1")
    asked = server.asked
    clock.tick(seconds=9)
    assert (await tokens.checked(token)).user_id == "usr_1"
    assert server.asked == asked
    clock.tick(seconds=2)
    with pytest.raises(ConnectionRefusedError):
        await tokens.checked(token)
    assert server.asked == asked + 1


class Unlisted(MemoryAuthorizationServer):
    """Takes tokens but cannot list the connections."""

    async def connections(self, user_id: str) -> list[AppConnection]:
        raise ConnectError("the authorization server sent too many pages")


async def test_a_list_that_cannot_be_read_names_the_app_by_its_id(
    clock: Clock,
) -> None:
    server = Unlisted()
    server.register("An app", ("https://claude.example/back",), "app-1")
    consent = server.start_consent("app-1", "usr_1")
    await server.accept_consent(consent, ("mail",), (MCP,))
    token = server.issue("usr_1", "app-1", (MCP,)).get_secret_value()
    held = await ConnectionTokens(server, lambda: (MCP,), clock=clock).checked(token)
    assert (held.user_id, held.app_id, held.app_name) == ("usr_1", "app-1", "app-1")


async def test_what_is_kept_is_still_checked_against_the_user(
    setup: Setup,
) -> None:
    token = await setup.connected()
    await setup.auth.connected.authenticate(token)
    setup.factors.held.clear()
    with pytest.raises(ConnectionRefusedError):
        await setup.auth.connected.authenticate(token)


async def test_ten_refused_tokens_lock_the_source_a_good_one_passes(
    setup: Setup,
) -> None:
    for _ in range(10):
        with pytest.raises(UnauthorizedError):
            await setup.auth.connected.authenticate("wrong", source=SOURCE)
    with pytest.raises(RateLimitedError):
        setup.auth.authenticate("mbx_" + "x" * 40, source=SOURCE)
    token = await setup.connected()
    access = await setup.auth.connected.authenticate(token, source=SOURCE)
    assert access.user_id == "usr_1"


async def test_a_token_that_ran_out_is_told_so_from_a_locked_out_source(
    setup: Setup,
) -> None:
    """Behind an MCP server many apps share one address: a token that
    ran out answers 401, so its app renews it, and not 429."""
    for _ in range(10):
        with pytest.raises(UnauthorizedError):
            await setup.auth.connected.authenticate("wrong", source=SOURCE)
    consent = setup.server.start_consent("app-1", "usr_1")
    await setup.server.accept_consent(consent, ("mail",), (MCP,))
    ran_out = setup.server.issue("usr_1", "app-1", (MCP,), timedelta(seconds=-1))
    with pytest.raises(ConnectionRefusedError):
        await setup.auth.connected.authenticate(
            ran_out.get_secret_value(), source=SOURCE
        )
    with pytest.raises(RateLimitedError):
        setup.auth.authenticate("mbx_" + "x" * 40, source=SOURCE)


async def test_a_server_away_counts_nothing(setup: Setup) -> None:
    setup.server.away = True
    for _ in range(12):
        with pytest.raises(ConnectUnavailableError):
            await setup.auth.connected.authenticate("any", source=SOURCE)
    setup.server.away = False
    with pytest.raises(ConnectionRefusedError):
        await setup.auth.connected.authenticate("wrong", source=SOURCE)


async def test_without_an_authorization_server_every_such_token_is_refused(
    clock: Clock,
) -> None:
    setup = Setup(clock)
    auth = AuthService(
        setup.users,
        InMemoryRoleRepository(),
        InMemoryTokenRepository(),
        setup.passwords,
        clock=clock,
    )
    with pytest.raises(UnauthorizedError) as refused:
        await auth.connected.authenticate("any")
    assert str(refused.value) == REFUSED


async def test_work_a_connection_left_runs_while_its_user_could_connect(
    setup: Setup,
) -> None:
    access = setup.auth.connected.access("usr_1", "app-1")
    assert access is not None and access.connection == "app-1"
    setup.factors.held.clear()
    assert setup.auth.connected.access("usr_1", "app-1") is None
    assert setup.auth.connected.access("usr_9", "app-1") is None


def test_what_keeps_a_user_from_a_connection_is_named(setup: Setup) -> None:
    user = setup.users.get("usr_1")
    assert setup.auth.connected.refusal(user) is None
    setup.factors.held.clear()
    assert setup.auth.connected.refusal(user) == "the user has no second factor"
    api_only = user.model_copy(update={"ui_sign_in": False})
    assert setup.auth.connected.refusal(api_only) == "the user signs in to the API only"


class Kept(ActivityLog):
    """Keeps every activity, for a test to read."""

    def __init__(self, clock: Clock) -> None:
        super().__init__(clock)
        self.said: list[Activity] = []

    def record(self, activity: Any) -> Any:
        self.said.append(activity)
        return super().record(activity)


async def test_refused_tokens_lock_a_source_once_and_its_lockout_ends(
    clock: Clock,
) -> None:
    """Anyone can send such a token: a lockout is told when it starts and
    when it ends, whatever comes in between, and is never moved on."""
    log = Kept(clock)
    setup = Setup(clock, activity=log)
    for n in range(120):
        with pytest.raises(ConnectionRefusedError):
            await setup.auth.connected.authenticate("wrong", source=SOURCE)
        if n > 10:
            clock.tick(seconds=5)
    assert [type(a) for a in log.said] == [SourceLockedOut]
    clock.tick(minutes=6)
    with pytest.raises(UnauthorizedError):
        setup.auth.authenticate("mbx_" + "x" * 40, source=SOURCE)
    assert [type(a) for a in log.said] == [SourceLockedOut, LockoutEnded]


async def test_the_end_of_a_lockout_is_told_at_the_next_refused_token(
    clock: Clock,
) -> None:
    log = Kept(clock)
    setup = Setup(clock, activity=log)
    for _ in range(10):
        with pytest.raises(ConnectionRefusedError):
            await setup.auth.connected.authenticate("wrong", source=SOURCE)
    clock.tick(minutes=15)
    with pytest.raises(ConnectionRefusedError):
        await setup.auth.connected.authenticate("wrong", source=SOURCE)
    assert [type(a) for a in log.said] == [SourceLockedOut, LockoutEnded]
