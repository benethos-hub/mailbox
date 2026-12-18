"""The token of a connection (CONCEPT 7.9): a bearer the authorization
server issued to an app a person connected, asked for at the server.

What the server said of a token that holds is kept a short while, found
by a digest of the token, so not every request asks the server. A token
that does not hold is never kept: it is asked for again each time and
counts against its source each time, as a wrong API token does."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import SecretStr

from benethos_mailbox_common.values import secret

from ...common import bounded
from ...common.clock import utc_now
from ...data.connect import AuthorizationServer, KeepsConnections
from ...data.models import User
from ...errors import UnauthorizedError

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
        return "the user has no second factor"
    return None


class ConnectionTokens:
    """``resources``: the addresses whose tokens are taken."""

    def __init__(
        self,
        server: AuthorizationServer,
        resources: tuple[str, ...],
        *,
        clock: Callable[[], datetime] = utc_now,
        most: int = MOST_KEPT,
    ) -> None:
        self._server = server
        self._resources = frozenset(resources)
        self._clock = clock
        self._most = most
        self._kept: dict[str, Held] = {}

    async def checked(self, token: str) -> Held:
        """Whose ``token`` is, or ``ConnectionRefusedError``. The server
        away raises its own error, and nothing is kept."""
        key = secret.digest(token)
        now = self._clock()
        kept = self._kept.get(key)
        if kept is not None and kept.until > now:
            return kept
        said = await self._server.token(SecretStr(token))
        if not said.active or not said.user_id or not said.app_id:
            self._kept.pop(key, None)
            raise ConnectionRefusedError(DOES_NOT_HOLD, said.app_id, said.user_id)
        resources = tuple(
            dict.fromkeys(a for a in said.audience if a in self._resources)
        )
        if not resources:
            raise ConnectionRefusedError(OTHER_ADDRESS, said.app_id, said.user_id)
        until = now + KEEP
        if said.expires_at is not None:
            until = min(until, said.expires_at)
        name = await self._name(said.user_id, said.app_id)
        held = Held(said.user_id, said.app_id, name, until, resources)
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
        for key, held in list(self._kept.items()):
            if held.user_id == user_id and app_id in (None, held.app_id):
                del self._kept[key]

    async def _name(self, user_id: str, app_id: str) -> str:
        """The name the app gave itself, where the server lists the
        connections, else its id."""
        if not isinstance(self._server, KeepsConnections):
            return app_id
        for connection in await self._server.connections(user_id):
            if connection.app.id == app_id:
                return connection.app.name or app_id
        return app_id
