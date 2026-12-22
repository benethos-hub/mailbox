"""The connected apps of users (CONCEPT 7.9), listed and ended. A user
sees and ends its own without a right, another's with
``list_connections`` or ``end_connection`` and holding every right that
user has, as with tokens. The right is asked first, so a caller without
it is refused on every installation, also without an authorization
server. The connections live at that server: nothing of them is stored
here."""

from __future__ import annotations

from collections.abc import Callable

from ...common.names import app_name
from ...data.connect import KeepsConnections
from ...data.models import AppConnection, Page, User
from ...data.storage import UserRepository
from ...errors import ConnectError, NotFoundError, missing
from .. import paging
from ..activity import ActivityLog, Actor
from ..activity import connect as said
from ..auth import ConnectionTokens
from ..rights import Access, through_connection
from .rules import UserRules

NONE = "no app connects to this service"
BY_NAME = paging.Order[AppConnection]("c_", lambda c: (c.app.name.casefold(), c.app.id))

# Cancels what a user's connection left in the outbox: the user, the
# credential of one connection or None for every one. How many.
EndSends = Callable[[str, str | None], int]


class ConnectionService:
    def __init__(
        self,
        server: KeepsConnections | None,
        tokens: ConnectionTokens | None,
        users: UserRepository,
        rules: UserRules,
        activity: ActivityLog,
        end_sends: EndSends,
    ) -> None:
        self._server = server
        self._tokens = tokens
        self._users = users
        self._rules = rules
        self._activity = activity
        self._end_sends = end_sends

    @property
    def offered(self) -> bool:
        """Whether apps connect to this service at all."""
        return self._server is not None

    async def list_connections(
        self, access: Access, user_id: str
    ) -> list[AppConnection]:
        """The apps the user allowed, each with the name it gave itself,
        shown without control characters."""
        self._owner(access, "list_connections", user_id)
        server = self._present()
        found = await server.connections(user_id)
        return [
            c.model_copy(
                update={
                    "app": c.app.model_copy(
                        update={"name": app_name(c.app.name, c.app.id)}
                    )
                }
            )
            for c in found
        ]

    async def holds(self, user_id: str, app_id: str) -> bool:
        """Whether the user still has the app connected, as far as the
        server keeps connections. Without one nothing here tells, and the
        connection holds. The server away raises its own error."""
        if self._server is None:
            return True
        found = await self._server.connections(user_id)
        return any(c.app.id == app_id for c in found)

    async def page_connections(
        self, access: Access, user_id: str, *, limit: int, cursor: str | None = None
    ) -> Page[AppConnection]:
        """A page of ``list_connections``, by the app's name regardless of
        case."""
        found = await self.list_connections(access, user_id)
        return paging.page(found, BY_NAME, limit=limit, cursor=cursor)

    async def end_connection(self, access: Access, user_id: str, app_id: str) -> str:
        """The connection ended at the server, its tokens refused at once,
        what it left in the outbox cancelled. Returns the app's name."""
        owner = self._owner(access, "end_connection", user_id)
        server = self._present()
        known = {c.app.id: c.app for c in await server.connections(user_id)}
        if app_id not in known:
            raise missing("connection", app_id)
        await server.end(user_id, app_id)
        if self._tokens is not None:
            self._tokens.forget(user_id, app_id)
        sends = self._end_sends(user_id, through_connection(app_id))
        name = app_name(known[app_id].name, app_id)
        self._activity.record(
            said.ConnectionEnded(
                by=Actor.of(access),
                app_id=app_id,
                app_name=name,
                user=owner,
                sends=sends,
            )
        )
        return name

    async def user_deleted(self, access: Access, user: User) -> None:
        """The connections of a deleted user end with it. The server away
        does not hold the deletion up: the user is gone, so its tokens
        are refused anyway. What they left in the outbox is cancelled
        either way."""
        if self._server is None:
            return
        sends = self._end_sends(user.id, None)
        if self._tokens is not None:
            self._tokens.forget(user.id)
        apps: int | None
        try:
            apps = len(await self._server.connections(user.id))
            await self._server.end_all(user.id)
        except ConnectError:
            apps = None
        if apps == 0 and not sends:
            return
        self._activity.record(
            said.ConnectionsGone(by=Actor.of(access), user=user, apps=apps, sends=sends)
        )

    def _owner(self, access: Access, operation: str, user_id: str) -> User:
        if user_id == access.user_id:
            return self._users.get(user_id)
        return self._rules.managed(access, operation, user_id)

    def _present(self) -> KeepsConnections:
        if self._server is None:
            raise NotFoundError(NONE)
        return self._server
