"""An authorization server in memory, for tests and local development.
No network. Tests register apps, start sign-ins and consents, and issue
tokens here, as a real server would on its own pages and endpoints."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from ...errors import ConnectUnavailableError, NotFoundError
from ..models import (
    AppConnection,
    ConnectApp,
    ConnectConsent,
    ConnectSignIn,
    ConnectToken,
)

# Where the server sends a browser next: a page of its own.
SERVER = "https://auth.example.org"
UNKNOWN = "the request is unknown or was used"


@dataclass
class Issued:
    """A token the server issued, for a user and an app."""

    user_id: str
    app_id: str
    audience: tuple[str, ...]
    expires_at: datetime
    active: bool = True


@dataclass
class MemoryAuthorizationServer:
    """``away``: the server does not answer. ``refused``: the reasons the
    server was told, in order. ``accepted``: the user and the grant of
    each consent accepted."""

    apps: dict[str, ConnectApp] = field(default_factory=dict)
    away: bool = False
    refused: list[str] = field(default_factory=list)
    accepted: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
    _sign_ins: dict[str, ConnectSignIn] = field(default_factory=dict)
    _consents: dict[str, ConnectConsent] = field(default_factory=dict)
    _tokens: dict[str, Issued] = field(default_factory=dict)
    _connections: dict[tuple[str, str], datetime] = field(default_factory=dict)
    asked: int = 0

    # --- what a test does as the server's own pages would ----------------

    def register(
        self, name: str, redirects: tuple[str, ...], app_id: str | None = None
    ) -> ConnectApp:
        app = ConnectApp(
            id=app_id or f"app-{len(self.apps) + 1}", name=name, redirects=redirects
        )
        self.apps[app.id] = app
        return app

    def start_sign_in(
        self,
        app_id: str,
        resource: tuple[str, ...] = (),
        user_id: str | None = None,
    ) -> str:
        """A sign-in the server hands over. With ``user_id`` the server
        knows the person already and would skip the step."""
        challenge = secrets.token_urlsafe(16)
        self._sign_ins[challenge] = ConnectSignIn(
            app=self.apps[app_id],
            skip=user_id is not None,
            user_id=user_id,
            resource=resource,
        )
        return challenge

    def start_consent(
        self, app_id: str, user_id: str, resource: tuple[str, ...] = ()
    ) -> str:
        """A consent the server hands over. One the user gave before is
        skipped."""
        challenge = secrets.token_urlsafe(16)
        self._consents[challenge] = ConnectConsent(
            app=self.apps[app_id],
            user_id=user_id,
            skip=(user_id, app_id) in self._connections,
            resource=resource,
        )
        return challenge

    def issue(
        self,
        user_id: str,
        app_id: str,
        audience: tuple[str, ...],
        lifetime: timedelta = timedelta(hours=1),
    ) -> SecretStr:
        token = secrets.token_urlsafe(24)
        self._tokens[token] = Issued(
            user_id, app_id, audience, datetime.now(UTC) + lifetime
        )
        return SecretStr(token)

    # --- AuthorizationServer ------------------------------------------------

    async def token(self, token: SecretStr) -> ConnectToken:
        self._answer()
        issued = self._tokens.get(token.get_secret_value())
        if (
            issued is None
            or not issued.active
            or issued.expires_at <= datetime.now(UTC)
            or (issued.user_id, issued.app_id) not in self._connections
        ):
            return ConnectToken(active=False)
        return ConnectToken(
            active=True,
            user_id=issued.user_id,
            app_id=issued.app_id,
            audience=issued.audience,
            expires_at=issued.expires_at,
        )

    async def ready(self) -> bool:
        return not self.away

    async def close(self) -> None:
        return None

    # --- HandsSignIn --------------------------------------------------------

    async def sign_in(self, challenge: str) -> ConnectSignIn:
        self._answer()
        if challenge not in self._sign_ins:
            raise NotFoundError(UNKNOWN)
        return self._sign_ins[challenge]

    async def accept_sign_in(self, challenge: str, user_id: str) -> str:
        request = await self.sign_in(challenge)
        del self._sign_ins[challenge]
        consent = self.start_consent(request.app.id, user_id, request.resource)
        return f"{SERVER}/consent?consent_challenge={consent}"

    async def refuse_sign_in(self, challenge: str, reason: str) -> str:
        request = await self.sign_in(challenge)
        del self._sign_ins[challenge]
        self.refused.append(reason)
        return _denied(request.app)

    async def consent(self, challenge: str) -> ConnectConsent:
        self._answer()
        if challenge not in self._consents:
            raise NotFoundError(UNKNOWN)
        return self._consents[challenge]

    async def accept_consent(
        self, challenge: str, scopes: tuple[str, ...], audience: tuple[str, ...]
    ) -> str:
        request = await self.consent(challenge)
        del self._consents[challenge]
        self._connections.setdefault(
            (request.user_id, request.app.id), datetime.now(UTC)
        )
        self.accepted.append((request.user_id, request.app.id, audience))
        return f"{request.app.redirects[0]}?code=issued"

    async def refuse_consent(self, challenge: str, reason: str) -> str:
        request = await self.consent(challenge)
        del self._consents[challenge]
        self.refused.append(reason)
        return _denied(request.app)

    # --- KeepsConnections ---------------------------------------------------

    async def connections(self, user_id: str) -> list[AppConnection]:
        self._answer()
        return [
            AppConnection(app=self.apps[app_id], since=since)
            for (user, app_id), since in sorted(self._connections.items())
            if user == user_id
        ]

    async def end(self, user_id: str, app_id: str) -> None:
        self._answer()
        self._connections.pop((user_id, app_id), None)
        for issued in self._tokens.values():
            if (issued.user_id, issued.app_id) == (user_id, app_id):
                issued.active = False

    async def end_all(self, user_id: str) -> None:
        self._answer()
        for user, app_id in list(self._connections):
            if user == user_id:
                await self.end(user, app_id)

    def _answer(self) -> None:
        self.asked += 1
        if self.away:
            raise ConnectUnavailableError()


def _denied(app: ConnectApp) -> str:
    return f"{app.redirects[0]}?error=access_denied" if app.redirects else SERVER
