"""The registered apps nobody connected with, removed once they are a
day old. An app a connection of any user names stays, whatever its age,
and so does one the server gives no date. A server that fails ends the
round: nothing more is removed, and what went is still recorded."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.data.storage import InMemoryUserRepository
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.activity.base import Activity
from benethos_mailbox_service.domain.activity.catalogue.connect import AppsRemoved
from benethos_mailbox_service.domain.activity.catalogue.system import RoundFailed
from benethos_mailbox_service.domain.connect import UNUSED_APP_AGE, UnusedApps
from benethos_mailbox_service.domain.connect.apps import PAUSE
from benethos_mailbox_service.errors import ConnectUnavailableError

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
OLD = NOW - UNUSED_APP_AGE - timedelta(minutes=1)
BACK = ("https://claude.example/back",)


class Kept(ActivityLog):
    """The activity log, keeping what was recorded."""

    def __init__(self) -> None:
        super().__init__()
        self.kept: list[Activity] = []

    def record(self, activity: Any) -> Any:
        self.kept.append(activity)
        return super().record(activity)


class Failing(MemoryAuthorizationServer):
    """A server that fails at its removal number ``at``."""

    def __init__(self, at: int) -> None:
        super().__init__()
        self.at = at
        self.tried = 0

    async def remove_app(self, app_id: str) -> None:
        self.tried += 1
        if self.tried == self.at:
            raise ConnectUnavailableError()
        await super().remove_app(app_id)


def _setup(
    server: MemoryAuthorizationServer | None = None,
) -> tuple[MemoryAuthorizationServer, UnusedApps, Kept]:
    server = server or MemoryAuthorizationServer()
    users = InMemoryUserRepository()
    users.save(User(id="usr_1", name="owner"))
    users.save(User(id="usr_2", name="other"))
    activity = Kept()
    return server, UnusedApps(server, users, activity, clock=lambda: NOW), activity


async def _connect(
    server: MemoryAuthorizationServer, user_id: str, app_id: str
) -> None:
    challenge = server.start_consent(app_id, user_id)
    await server.accept_consent(challenge, (), ())


async def test_an_old_app_without_a_connection_is_removed() -> None:
    server, apps, activity = _setup()
    server.register("Left", BACK, "app-left", registered_at=OLD)

    assert await apps.remove_unused_apps(NOW) == 1

    assert server.removed == ["app-left"]
    assert [type(a) for a in activity.kept] == [AppsRemoved]
    said = "removed 1 registered app that no connection named"
    assert activity.kept[0].says() == said


async def test_an_old_app_a_connection_of_any_user_names_stays() -> None:
    server, apps, activity = _setup()
    server.register("Used", BACK, "app-used", registered_at=OLD)
    server.register("Left", BACK, "app-left", registered_at=OLD)
    await _connect(server, "usr_2", "app-used")

    assert await apps.remove_unused_apps(NOW) == 1

    assert server.removed == ["app-left"]
    assert [c.app.id for c in await server.connections("usr_2")] == ["app-used"]


async def test_an_app_of_today_and_one_without_a_date_stay() -> None:
    server, apps, activity = _setup()
    server.register("New", BACK, "app-new", registered_at=NOW - timedelta(hours=23))
    server.register("Undated", BACK, "app-undated", registered_at=OLD)
    server.registered["app-undated"] = None

    assert await apps.remove_unused_apps(NOW) == 0

    assert server.removed == []
    assert activity.kept == []


async def test_with_no_old_app_the_connections_are_not_asked() -> None:
    server, apps, _ = _setup()
    server.register("New", BACK, "app-new", registered_at=NOW)
    asked = server.asked

    await apps.remove_unused_apps(NOW)

    assert server.asked == asked + 1


async def test_a_server_that_fails_ends_the_round_and_what_went_is_recorded() -> None:
    server, apps, activity = _setup(Failing(at=2))
    for name in ("app-a", "app-b", "app-c"):
        server.register(name, BACK, name, registered_at=OLD)

    with pytest.raises(ConnectUnavailableError):
        await apps.remove_unused_apps(NOW)

    assert server.removed == ["app-a"]
    assert sorted(a.id for a in await server.apps()) == ["app-b", "app-c"]
    assert [a.count for a in activity.kept if isinstance(a, AppsRemoved)] == [1]


async def test_a_server_away_while_the_apps_are_read_removes_nothing() -> None:
    server, apps, activity = _setup()
    server.register("Left", BACK, "app-left", registered_at=OLD)
    server.away = True

    with pytest.raises(ConnectUnavailableError):
        await apps.remove_unused_apps(NOW)

    server.away = False
    assert server.removed == []
    assert activity.kept == []


class StopError(Exception):
    """Ends the loop in a test, at its first pause."""


async def test_the_loop_runs_a_round_at_once_then_pauses_a_day() -> None:
    server = MemoryAuthorizationServer()
    server.register("Left", BACK, "app-left", registered_at=OLD)
    users = InMemoryUserRepository()
    paused: list[float] = []

    async def sleep(seconds: float) -> None:
        paused.append(seconds)
        raise StopError

    apps = UnusedApps(server, users, Kept(), clock=lambda: NOW, sleep=sleep)
    with pytest.raises(StopError):
        await apps.run()

    assert server.removed == ["app-left"]
    assert paused == [PAUSE] == [24 * 60 * 60.0]


async def test_a_failed_round_is_recorded_and_the_loop_goes_on() -> None:
    server = MemoryAuthorizationServer()
    server.register("Left", BACK, "app-left", registered_at=OLD)
    server.away = True
    activity = Kept()

    async def sleep(seconds: float) -> None:
        raise StopError

    apps = UnusedApps(
        server, InMemoryUserRepository(), activity, clock=lambda: NOW, sleep=sleep
    )
    with pytest.raises(StopError):
        await apps.run()

    assert [type(a) for a in activity.kept] == [RoundFailed]
