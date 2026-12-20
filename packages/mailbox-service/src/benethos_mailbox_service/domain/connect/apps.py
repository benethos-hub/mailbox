"""Registered apps nobody connected with (CONCEPT 7.9). Anyone may
register an app at the authorization server without signing in, and the
server keeps every registration. Once a day the service removes those
older than a day that no connection of any user names. An app a
connection names is never removed, whatever its age."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import NoReturn, Protocol

import anyio

from ...common.clock import utc_now
from ...data.connect import KeepsApps, KeepsConnections
from ...data.storage import UserRepository
from ..activity import SERVICE, ActivityLog
from ..activity import connect as said
from ..rounds import rounds

# How old an app without a connection may grow before it is removed: a
# person who registers an app and signs in at once has a day for it.
UNUSED_APP_AGE = timedelta(days=1)
# One round when the service starts, then one a day.
PAUSE = 24 * 60 * 60.0


class AppServer(KeepsApps, KeepsConnections, Protocol):
    """A server that keeps the registrations of apps and the
    connections of users."""


class UnusedApps:
    def __init__(
        self,
        server: AppServer,
        users: UserRepository,
        activity: ActivityLog,
        clock: Callable[[], datetime] = utc_now,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        self._server = server
        self._users = users
        self._activity = activity
        self._clock = clock
        self._sleep = sleep

    async def run(self) -> NoReturn:
        """Until cancelled. A failure ends a round, never the loop."""
        await rounds(
            self.round,
            pause=PAUSE,
            sleep=self._sleep,
            activity=self._activity,
            by=SERVICE,
        )

    async def round(self) -> None:
        await self.remove_unused_apps(self._clock())

    async def remove_unused_apps(
        self, now: datetime, older_than: timedelta = UNUSED_APP_AGE
    ) -> int:
        """The apps registered before ``now`` less ``older_than`` that no
        connection of any user names, removed, and how many. An app the
        server gives no date is kept. A call to the server that fails
        ends the round: nothing more is removed, and the error goes up.
        The apps are read before the connections, so an app connected
        before the connections are read is kept."""
        before = now - older_than
        old = [
            app.id
            for app in await self._server.apps()
            if app.registered_at is not None and app.registered_at < before
        ]
        if not old:
            return 0
        connected: set[str] = set()
        for user in self._users.list():
            found = await self._server.connections(user.id)
            connected.update(connection.app.id for connection in found)
        removed = 0
        try:
            for app_id in old:
                if app_id not in connected:
                    await self._server.remove_app(app_id)
                    removed += 1
        finally:
            if removed:
                self._activity.record(said.AppsRemoved(by=SERVICE, count=removed))
        return removed
