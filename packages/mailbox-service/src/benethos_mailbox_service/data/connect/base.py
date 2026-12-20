"""The seam of the authorization server, cut into what a server can do,
as the mail providers are: ``AuthorizationServer``, which every server
fulfils, and a protocol for each thing a server may do beyond it.

The records are this service's own (``data/models/connect.py``). Nothing
of a server's names goes through the seam. A challenge is the opaque
value a server hands a browser for a sign-in or a consent: passed on as
it came, never logged."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import SecretStr

from ..models import (
    AppConnection,
    ConnectConsent,
    ConnectSignIn,
    ConnectToken,
    RegisteredApp,
)


@runtime_checkable
class AuthorizationServer(Protocol):
    """What every authorization server does: say what a token is, and
    whether it answers."""

    async def token(self, token: SecretStr) -> ConnectToken:
        """What the server says of ``token``. A token it does not know
        is not active."""
        ...

    async def ready(self) -> bool:
        """Whether the server answers now."""
        ...

    async def close(self) -> None: ...


@runtime_checkable
class HandsSignIn(Protocol):
    """A server without pages of its own: it hands the sign-in and the
    consent to this service and is told the outcome. Each answer that
    goes on is the address the browser goes to next."""

    async def sign_in(self, challenge: str) -> ConnectSignIn:
        """The sign-in behind ``challenge``. ``NotFoundError`` for one
        that is unknown or was used. The app is shown as it was
        registered when the request began, and a server behind this seam
        must hold the request's address to that registration."""
        ...

    async def accept_sign_in(self, challenge: str, user_id: str) -> str: ...

    async def refuse_sign_in(self, challenge: str, reason: str) -> str:
        """``reason``: fixed words of this service, for the app."""
        ...

    async def consent(self, challenge: str) -> ConnectConsent:
        """The consent behind ``challenge``. ``NotFoundError`` for one
        that is unknown or was used. The app is shown as it was
        registered when the request began, and a server behind this seam
        must hold the request's address to that registration."""
        ...

    async def accept_consent(
        self, challenge: str, scopes: tuple[str, ...], audience: tuple[str, ...]
    ) -> str:
        """Allowed and remembered until the connection is ended."""
        ...

    async def refuse_consent(self, challenge: str, reason: str) -> str: ...


@runtime_checkable
class KeepsConnections(Protocol):
    """A server that keeps what a person allowed, by user."""

    async def connections(self, user_id: str) -> list[AppConnection]: ...

    async def end(self, user_id: str, app_id: str) -> None:
        """The connection ended, the tokens issued for it refused from
        now on. Nothing to end is no error."""
        ...

    async def end_all(self, user_id: str) -> None: ...


@runtime_checkable
class KeepsApps(Protocol):
    """A server that keeps the registrations of apps, whether a person
    connected them or not, and removes one on request."""

    async def apps(self) -> list[RegisteredApp]: ...

    async def remove_app(self, app_id: str) -> None:
        """The registration removed. One already gone is no error."""
        ...
