"""Ory Hydra behind the seam, through its admin API.

The one module that knows Hydra's paths, fields and answers. What it
sends and reads, as measured on Hydra v26.2.0:

- the sign-in: ``GET /admin/oauth2/auth/requests/login``, then
  ``PUT .../login/accept`` or ``.../login/reject``
- the consent: ``GET /admin/oauth2/auth/requests/consent``, then
  ``PUT .../consent/accept`` or ``.../consent/reject``
- a token: ``POST /admin/oauth2/introspect``
- the connections: ``GET`` and ``DELETE /admin/oauth2/auth/sessions/consent``
- the registered apps: ``GET /admin/clients`` and ``DELETE /admin/clients/{id}``,
  paged as the connections are, a ``Link`` with ``rel="next"`` and its
  ``page_token``. A delete answers 204 and takes the app's tokens and
  remembered consents with it, an app that is gone answers 404
- whether it answers: ``GET /health/ready``

Hydra does not read the ``resource`` of an authorization request. The
addresses an app asked for are the ``resource`` values of
``request_url``, the request as the app sent it, which the sign-in and
the consent carry. The consent grants no audience, since Hydra checks
one against the app's registration at a renewal, and an app that
registered itself has none. The addresses go onto the access token as
``session.access_token.mailbox_resources`` instead, and the
introspection hands them back under ``ext``, for a renewed token as
well. A token without them is for no address.

An answer that is not what this module expects is a ``ConnectError``
that never holds the server's text. The server away is a
``ConnectUnavailableError``. A challenge the server does not know is a
``NotFoundError``. One used before Hydra v26.2.0 still answers, and
accepts again (measured by live/mailbox-service/connect.py)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any, TypeVar
from urllib.parse import parse_qs, quote, urlsplit

from pydantic import Field, RootModel, SecretStr

from ...errors import (
    ConnectError,
    ConnectUnavailableError,
    NotFoundError,
    ProviderError,
    ProviderUnavailableError,
)
from ..models import (
    AppConnection,
    ConnectApp,
    ConnectConsent,
    ConnectSignIn,
    ConnectToken,
    RegisteredApp,
)
from ..protocols import Answer, BesideClient, wire

ADMIN = "/admin/oauth2"
UNKNOWN = "the request is unknown or was used"
# What a challenge the server does not know answers: 404 on Hydra
# v26.2.0, the others for a version that tells one handled before.
GONE = frozenset({400, 404, 409, 410})
# A server that asks to be asked again later, or a gateway before it.
BUSY = frozenset({429, 502, 503, 504})
# The connections of a user, asked for in pages of this size, at most
# this many pages: 10,000 connections. One remembered consent carries the
# whole client and its request, about 2.4 KB measured on Hydra v26.2.0,
# so a page of 100 stays well below the 1 MiB an answer may have.
PAGE_SIZE = 100
MOST_PAGES = 100
# The registered apps, in pages of this size, at most this many pages:
# 100,000 apps. A registration may carry what its app writes into it,
# 64 KB at most at the door of the folders here, so a page of 10 stays
# below the 1 MiB an answer may have.
APP_PAGE_SIZE = 10
MOST_APP_PAGES = 10_000
# The error an app is told when a sign-in or a consent is refused.
DENIED = "access_denied"
# The addresses an app asked a token for: at most this many, each at
# most this long. More or longer are dropped.
MOST_RESOURCES = 8
LONGEST_RESOURCE = 2048
# Where the addresses a token is for travel with it: data of this
# service on the access token, which Hydra hands back at introspection
# under ``ext``. Hydra's own audience is not used, since it checks that
# against the app's registration when a token is renewed.
RESOURCES = "mailbox_resources"
# The kind of token a request may carry: an access token, never a refresh
# token.
ACCESS = "access_token"
_NEXT = re.compile(r'<([^>]*)>\s*;\s*rel="?next"?')


W = TypeVar("W", bound=wire.Shape | RootModel[Any])


class _Client(wire.Shape):
    client_id: str
    client_name: str | None = None
    redirect_uris: list[str] | None = None

    def app(self) -> ConnectApp:
        return ConnectApp(
            id=self.client_id,
            name=self.client_name or "",
            redirects=tuple(self.redirect_uris or ()),
        )


class _Request(wire.Shape):
    client: _Client
    skip: bool = False
    subject: str | None = None
    requested_access_token_audience: list[str] | None = None
    requested_scope: list[str] | None = None
    request_url: str | None = None

    def resource(self) -> tuple[str, ...]:
        """The addresses the app asked a token for: Hydra's audience,
        then the ``resource`` values of the authorization request as the
        app sent it, which Hydra does not read itself. Each once, in
        order, within the bounds. The request's address is read for them
        alone, and kept nowhere."""
        asked = [
            *(self.requested_access_token_audience or ()),
            *_asked(self.request_url),
        ]
        kept = [a for a in dict.fromkeys(asked) if a and len(a) <= LONGEST_RESOURCE]
        return tuple(kept[:MOST_RESOURCES])


class _Registered(wire.Shape):
    client_id: str
    created_at: datetime | None = None

    def app(self) -> RegisteredApp:
        return RegisteredApp(id=self.client_id, registered_at=self.created_at)


class _Registrations(RootModel[list[_Registered]]):
    """A page of the registered apps."""


class _Redirect(wire.Shape):
    redirect_to: str


class _Ext(wire.Shape):
    """What this service gave the token at the consent: its addresses
    under ``RESOURCES``. What is not a list of texts counts as none."""

    resources: Annotated[tuple[str, ...] | None, wire.OrNone] = Field(
        default=None, alias=RESOURCES
    )


class _Introspection(wire.Shape):
    active: bool
    # Hydra answers a refresh token as well, named here.
    token_use: str | None = None
    sub: str | None = None
    client_id: str | None = None
    ext: Annotated[_Ext | None, wire.OrNone] = None
    exp: int | None = None

    def audience(self) -> tuple[str, ...]:
        """The addresses this service gave the token."""
        if self.ext is None:
            return ()
        return self.ext.resources or ()


class _Session(wire.Shape):
    consent_request: _Request
    handled_at: datetime | None = None


class _Sessions(RootModel[list[_Session]]):
    """A page of the consents a user remembered."""


class HydraAuthorizationServer:
    """``admin_url``: where the service reaches Hydra's admin API."""

    def __init__(self, admin_url: str, client: BesideClient) -> None:
        self._admin = admin_url.rstrip("/")
        self._client = client

    # --- AuthorizationServer ------------------------------------------------

    async def token(self, token: SecretStr) -> ConnectToken:
        answer = await self._call(
            "POST",
            f"{ADMIN}/introspect",
            form={"token": token.get_secret_value(), "token_type_hint": ACCESS},
        )
        said = _read(_Introspection, self._ok(answer))
        # The hint alone does not hold: Hydra falls back to a refresh
        # token, which must never act as a bearer.
        if not said.active or said.token_use != ACCESS:
            return ConnectToken(active=False)
        return ConnectToken(
            active=True,
            user_id=said.sub or None,
            app_id=said.client_id or None,
            audience=said.audience(),
            expires_at=(
                datetime.fromtimestamp(said.exp, UTC) if said.exp is not None else None
            ),
        )

    async def ready(self) -> bool:
        try:
            answer = await self._call("GET", "/health/ready")
        except ConnectError:
            return False
        return answer.ok

    async def close(self) -> None:
        await self._client.close()

    # --- HandsSignIn --------------------------------------------------------

    async def sign_in(self, challenge: str) -> ConnectSignIn:
        said = _read(_Request, await self._challenge("GET", "login", challenge))
        return ConnectSignIn(
            app=said.client.app(),
            skip=said.skip,
            user_id=said.subject or None,
            resource=said.resource(),
        )

    async def accept_sign_in(self, challenge: str, user_id: str) -> str:
        body = {"subject": user_id, "remember": False}
        return await self._redirect("login/accept", challenge, body)

    async def refuse_sign_in(self, challenge: str, reason: str) -> str:
        body = {"error": DENIED, "error_description": reason}
        return await self._redirect("login/reject", challenge, body)

    async def consent(self, challenge: str) -> ConnectConsent:
        said = _read(_Request, await self._challenge("GET", "consent", challenge))
        if not said.subject:
            raise ConnectError("the authorization server named no user")
        return ConnectConsent(
            app=said.client.app(),
            user_id=said.subject,
            skip=said.skip,
            resource=said.resource(),
            scopes=tuple(said.requested_scope or ()),
        )

    async def accept_consent(
        self, challenge: str, scopes: tuple[str, ...], audience: tuple[str, ...]
    ) -> str:
        body = {
            "grant_scope": list(scopes),
            "session": {"access_token": {RESOURCES: list(audience)}},
            "remember": True,
            "remember_for": 0,
        }
        return await self._redirect("consent/accept", challenge, body)

    async def refuse_consent(self, challenge: str, reason: str) -> str:
        body = {"error": DENIED, "error_description": reason}
        return await self._redirect("consent/reject", challenge, body)

    # --- KeepsConnections ---------------------------------------------------

    async def connections(self, user_id: str) -> list[AppConnection]:
        """Read page by page. A list longer than ``MOST_PAGES`` pages
        fails whole with ``ConnectError``."""
        found: list[AppConnection] = []
        params: dict[str, str] = {"subject": user_id, "page_size": str(PAGE_SIZE)}
        for _ in range(MOST_PAGES):
            answer = await self._call(
                "GET", f"{ADMIN}/auth/sessions/consent", params=params
            )
            page = _read(
                _Sessions, self._ok(answer), "the authorization server sent no list"
            )
            for session in page.root:
                found.append(
                    AppConnection(
                        app=session.consent_request.client.app(),
                        since=session.handled_at,
                    )
                )
            token = _next_page(answer.headers.get("link", ""))
            if token is None:
                return found
            params = {**params, "page_token": token}
        raise ConnectError("the authorization server sent too many pages")

    async def end(self, user_id: str, app_id: str) -> None:
        await self._end({"subject": user_id, "client": app_id})

    async def end_all(self, user_id: str) -> None:
        await self._end({"subject": user_id, "all": "true"})

    # --- KeepsApps ----------------------------------------------------------

    async def apps(self) -> list[RegisteredApp]:
        """Read page by page. A list longer than ``MOST_APP_PAGES`` pages
        fails whole with ``ConnectError``."""
        found: list[RegisteredApp] = []
        params: dict[str, str] = {"page_size": str(APP_PAGE_SIZE)}
        for _ in range(MOST_APP_PAGES):
            answer = await self._call("GET", "/admin/clients", params=params)
            page = _read(
                _Registrations,
                self._ok(answer),
                "the authorization server sent no list",
            )
            found.extend(registered.app() for registered in page.root)
            token = _next_page(answer.headers.get("link", ""))
            if token is None:
                return found
            params = {**params, "page_token": token}
        raise ConnectError("the authorization server sent too many pages")

    async def remove_app(self, app_id: str) -> None:
        """A 404 counts as removed. Hydra takes the tokens and remembered
        consents of a removed app with it: they are refused from then on.
        The service removes only an app no connection names."""
        answer = await self._call("DELETE", f"/admin/clients/{quote(app_id, safe='')}")
        if answer.status != 404:
            self._ok(answer, body=False)

    # --- the wire -----------------------------------------------------------

    async def _end(self, params: dict[str, str]) -> None:
        answer = await self._call(
            "DELETE", f"{ADMIN}/auth/sessions/consent", params=params
        )
        if answer.status != 404:
            self._ok(answer, body=False)

    async def _challenge(
        self, method: str, step: str, challenge: str, body: Any = None
    ) -> Any:
        kind = step.split("/")[0]
        answer = await self._call(
            method,
            f"{ADMIN}/auth/requests/{step}",
            params={f"{kind}_challenge": challenge},
            json_body=body,
        )
        if answer.status in GONE:
            raise NotFoundError(UNKNOWN)
        return self._ok(answer)

    async def _redirect(self, step: str, challenge: str, body: Any) -> str:
        said = _read(_Redirect, await self._challenge("PUT", step, challenge, body))
        return said.redirect_to

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        form: dict[str, str] | None = None,
        json_body: Any = None,
    ) -> Answer:
        try:
            return await self._client.request(
                method,
                self._admin + path,
                params=params,
                form=form,
                json_body=json_body,
            )
        except ProviderUnavailableError:
            raise ConnectUnavailableError() from None
        except ProviderError:
            raise ConnectError("the authorization server cannot be called") from None

    @staticmethod
    def _ok(answer: Answer, *, body: bool = True) -> Any:
        if answer.status in BUSY:
            raise ConnectUnavailableError(int(answer.retry_after) or 30)
        if not answer.ok:
            raise ConnectError(
                f"the authorization server refused the request ({answer.status})"
            )
        if not body:
            return None
        try:
            return answer.json()
        except ProviderError:
            raise ConnectError("the authorization server sent no JSON") from None


def _read(
    shape: type[W],
    body: Any,
    failure: str = "the authorization server sent an answer of another form",
) -> W:
    """``body`` read as ``shape``, else ``ConnectError(failure)``."""
    try:
        return wire.parse_value(shape, body, failure)
    except ProviderError:
        raise ConnectError(failure) from None


def _asked(request_url: str | None) -> list[str]:
    """The ``resource`` values of an authorization request's address.
    One that cannot be read asks for none."""
    if not request_url:
        return []
    try:
        return parse_qs(urlsplit(request_url).query).get("resource", [])
    except ValueError:
        return []


def _next_page(link: str) -> str | None:
    """The token of the next page a ``Link`` header names, if any."""
    found = _NEXT.search(link)
    if found is None:
        return None
    tokens = parse_qs(urlsplit(found.group(1)).query).get("page_token")
    return tokens[0] if tokens else None
