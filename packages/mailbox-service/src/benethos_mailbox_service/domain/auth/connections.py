"""The token of a connection (CONCEPT 7.9): a bearer the authorization
server issued to an app a person connected, asked for at the server.

What the server said of a token that holds is kept a short while, found
by a digest of the token, so not every request asks the server: 30
seconds at most, and no longer than the token holds. A connection ended
through the service is dropped from it at once. One ended at the server
alone shows when its answer runs out. A token that does not hold is
never kept: it is asked for again each time and counts against its
source, as a wrong API token does."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from pydantic import SecretStr

from benethos_mailbox_common.values import secret

from ...common import bounded
from ...common.clock import utc_now
from ...common.names import app_name
from ...data.connect import AuthorizationServer, KeepsConnections
from ...data.models import User
from ...errors import ConnectError, UnauthorizedError
from ..activity import ActivityLog, someone
from ..activity import auth as said
from ..rights import Access
from .lockouts import Lockouts

# How long what the server said of a token is kept, at most.
KEEP = timedelta(seconds=30)
# How many answers are kept at most.
MOST_KEPT = 10_000
# What a caller is told of a token refused, whatever the reason: the
# same as for an API token the service does not know.
REFUSED = "invalid or revoked token"

# Why a token of a connection is refused, in fixed words, for the log.
DOES_NOT_HOLD = "it does not hold"
OTHER_ADDRESS = "it is for another address"
MAY_NOT_CONNECT = "its user may not connect"


class ConnectionRefusedError(UnauthorizedError):
    """A token of a connection that is not taken. ``reason``: one of the
    fixed words above. ``app_id`` and ``user_id``: the app it was issued
    to and its user, where the server said."""

    def __init__(
        self, reason: str, app_id: str | None = None, user_id: str | None = None
    ) -> None:
        super().__init__(REFUSED)
        self.reason = reason
        self.app_id = app_id or None
        self.user_id = user_id or None


@dataclass(frozen=True, slots=True)
class Held:
    """A token of a connection that holds: its user, its app, the app's
    name as the server knows it, and until when it is kept. ``resources``:
    the addresses the token was made for that the service takes, empty for
    work a connection left behind."""

    user_id: str
    app_id: str
    app_name: str
    until: datetime
    resources: tuple[str, ...] = ()


# What keeps a user from a connection that it can set up itself.
NO_FACTOR = "the user has no second factor"


def refusal(
    user: User, *, has_password: bool, has_factor: bool, needs_factor: bool
) -> str | None:
    """What keeps ``user`` from a connection now, None when nothing does:
    a connection needs a sign-in to the UI with a password, and a second
    factor where the settings ask for one."""
    if user.disabled:
        return "the user is disabled"
    if not user.ui_sign_in:
        return "the user signs in to the API only"
    if not has_password:
        return "the user has no password"
    if needs_factor and not has_factor:
        return NO_FACTOR
    return None


class ConnectionTokens:
    """``resources``: the addresses whose tokens are taken, read at each
    call, so one added or removed while the service runs applies to the
    next."""

    def __init__(
        self,
        server: AuthorizationServer,
        resources: Callable[[], Collection[str]],
        *,
        clock: Callable[[], datetime] = utc_now,
        most: int = MOST_KEPT,
    ) -> None:
        self._server = server
        self._resources = resources
        self._clock = clock
        self._most = most
        self._kept: dict[str, Held] = {}
        # How often something was forgotten: a check that began before a
        # forget does not keep what it learned.
        self._forgets = 0

    async def checked(self, token: str) -> Held:
        """Whose ``token`` is, or ``ConnectionRefusedError``. The server
        away raises its own error, and nothing is kept."""
        key = secret.digest(token)
        now = self._clock()
        kept = self._kept.get(key)
        taken = frozenset(self._resources())
        if kept is not None and kept.until > now:
            still = tuple(a for a in kept.resources if a in taken)
            if not still:
                raise ConnectionRefusedError(OTHER_ADDRESS, kept.app_id, kept.user_id)
            return kept if still == kept.resources else replace(kept, resources=still)
        forgets = self._forgets
        said = await self._server.token(SecretStr(token))
        if not said.active or not said.user_id or not said.app_id:
            self._kept.pop(key, None)
            raise ConnectionRefusedError(DOES_NOT_HOLD, said.app_id, said.user_id)
        resources = tuple(dict.fromkeys(a for a in said.audience if a in taken))
        if not resources:
            raise ConnectionRefusedError(OTHER_ADDRESS, said.app_id, said.user_id)
        until = now + KEEP
        if said.expires_at is not None:
            until = min(until, said.expires_at)
        name = await self._name(said.user_id, said.app_id)
        held = Held(said.user_id, said.app_id, name, until, resources)
        if forgets != self._forgets:
            # A connection ended while the server was asked: this answer
            # holds for this call alone, the next one asks again.
            return held
        self._kept[key] = held
        bounded.trim(
            self._kept,
            self._most,
            gone=lambda h: h.until <= now,
            age=lambda h: h.until,
        )
        return held

    def forget(self, user_id: str, app_id: str | None = None) -> None:
        """What is kept for the tokens of a user's connection, or of all
        its connections, dropped at once."""
        self._forgets += 1
        for key, held in list(self._kept.items()):
            if held.user_id == user_id and app_id in (None, held.app_id):
                del self._kept[key]

    async def _name(self, user_id: str, app_id: str) -> str:
        """The name the app gave itself, where the server lists the
        connections, else its id. A list that cannot be read gives the
        id too: the token held, and the name only labels the caller."""
        if not isinstance(self._server, KeepsConnections):
            return app_id
        try:
            listed = await self._server.connections(user_id)
        except ConnectError:
            return app_id
        for connection in listed:
            if connection.app.id == app_id:
                return app_name(connection.app.name, app_id)
        return app_id


class ConnectionAuth:
    """Who calls with the token of a connection (CONCEPT 7.9), and what
    the user of a connection may do now. ``AuthService`` keeps one as
    ``connected``, and lends it what it knows of users."""

    def __init__(
        self,
        tokens: ConnectionTokens | None,
        *,
        lockouts: Lockouts,
        activity: ActivityLog,
        require_users: Callable[[], None],
        live_user: Callable[[str], User],
        access: Callable[[User, str | None, Held], Access],
        password_held: Callable[[str], bool],
        has_factor: Callable[[str], bool],
        needs_factor: Callable[[], bool],
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        """``tokens``: None without an authorization server.
        ``needs_factor``: whether a connection needs a second factor of
        its user, asked at each call."""
        self._tokens = tokens
        self._lockouts = lockouts
        self._activity = activity
        self._require_users = require_users
        self._live_user = live_user
        self._access = access
        self._password_held = password_held
        self._has_factor = has_factor
        self._needs_factor = needs_factor
        self._clock = clock

    async def authenticate(
        self, presented: str, *, source: str | None = None
    ) -> Access:
        """Whose rights the token of a connection carries, refused and
        counted against ``source`` as a wrong API token is. The
        authorization server away raises its own error, and nothing
        counts."""
        self._require_users()
        try:
            if self._tokens is None:
                raise UnauthorizedError(REFUSED)
            held = await self._tokens.checked(presented)
            access = self.access(held.user_id, held, source)
            if access is None:
                raise ConnectionRefusedError(MAY_NOT_CONNECT, held.app_id, held.user_id)
        except UnauthorizedError as exc:
            # A token the server does not take is told nothing more, as an
            # API token the service does not know: anyone can send one. A
            # refusal that names a user and an app is recorded.
            if isinstance(exc, ConnectionRefusedError) and exc.reason != DOES_NOT_HOLD:
                self._activity.record(
                    said.ConnectionRefused(
                        by=someone(source),
                        app_id=exc.app_id,
                        user_id=exc.user_id,
                        reason=exc.reason,
                    )
                )
            if source is not None:
                # With connected apps a refused token answers 401 also from
                # an address locked out, so an app knows to renew it: many
                # apps share one address behind an MCP server. The failure
                # counts and stops API tokens from that address, until it
                # is locked out: then nothing more counts.
                if self._tokens is None:
                    self._lockouts.check(source)
                    self._lockouts.failed(source)
                elif not self._lockouts.is_locked_out(source):
                    self._lockouts.failed(source)
            raise
        return access

    def access(
        self, user_id: str, connection: Held | str, source: str | None = None
    ) -> Access | None:
        """What the user of a connection may do now, as long as the user
        could make the connection now, None else. ``connection`` is what
        the authorization server answered, or the app's id of work the
        connection left to be done, such as a send in the outbox. Asks no
        server."""
        try:
            user = self._live_user(user_id)
        except UnauthorizedError:
            return None
        if self.refusal(user) is not None:
            return None
        if isinstance(connection, str):
            connection = Held(user_id, connection, connection, self._clock())
        return self._access(user, source, connection)

    def refusal(self, user: User) -> str | None:
        """What keeps ``user`` from a connection now, None when nothing
        does (``refusal`` of this module)."""
        return refusal(
            user,
            has_password=self._password_held(user.id),
            has_factor=self._has_factor(user.id),
            needs_factor=self._needs_factor(),
        )
