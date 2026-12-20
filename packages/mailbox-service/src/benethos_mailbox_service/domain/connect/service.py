"""Signing an app in and asking the person (CONCEPT 7.9): the decisions
of ``rules.py`` applied to what the authorization server hands over.
Each step answers what the page does next. Nothing of a challenge or of
the server's text reaches a page or a log line."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import TypeVar

from ...common.names import app_name
from ...data.connect import HandsSignIn
from ...data.models import ConnectApp
from ...data.storage import UserRepository
from ...errors import NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import connect as said
from ..auth import AuthService
from ..rights import Access
from .rules import app_hosts, app_refusal, audience_for

ANOTHER_USER = "it was started for another user"
NO_AUDIENCE = "it asks for an address this service does not serve"
NOT_ALLOWED = "the person did not allow it"
GONE = "the user no longer exists"


@dataclass(frozen=True, slots=True)
class Leave:
    """The browser goes on to ``address``, the authorization server's."""

    address: str


@dataclass(frozen=True, slots=True)
class Refused:
    """The app may not go on. ``why``: fixed words, for this service's
    own page. The server's address for a refusal is not followed."""

    why: str


@dataclass(frozen=True, slots=True)
class Missing:
    """The user may not connect: ``what`` keeps it from it."""

    what: str


@dataclass(frozen=True, slots=True)
class Ask:
    """The consent to ask: the app's id and the name it gave itself,
    the hosts it goes back to, the address its token will be for."""

    app_id: str
    name: str
    hosts: tuple[str, ...]
    audience: str


Step = TypeVar("Step", Refused, Missing)


@dataclass(frozen=True, slots=True)
class _Checked:
    app: ConnectApp
    scopes: tuple[str, ...]
    audience: str
    skip: bool


class ConnectService:
    """The sign-in and the consent of an app, for the signed-in user of
    the UI. ``hosts`` and ``loopback``: where an app may go back to.
    ``resources``: the addresses whose tokens the service takes. Each is
    asked at its use, so a change while the service runs applies to the
    next sign-in."""

    def __init__(
        self,
        server: HandsSignIn,
        auth: AuthService,
        users: UserRepository,
        activity: ActivityLog,
        *,
        hosts: Callable[[], Collection[str]],
        loopback: Callable[[], bool],
        resources: Callable[[], Collection[str]],
    ) -> None:
        self._server = server
        self._auth = auth
        self._users = users
        self._activity = activity
        self._hosts = hosts
        self._loopback = loopback
        self._resources = resources

    async def sign_in(
        self, access: Access, challenge: str
    ) -> Leave | Refused | Missing:
        """The sign-in of an app, for ``access``'s user."""
        request = await self._server.sign_in(_given(challenge))
        app = request.app
        why = app_refusal(app.redirects, frozenset(self._hosts()), self._loopback())
        if why is not None:
            await self._server.refuse_sign_in(challenge, why)
            return self._app_refused(access, app, why)
        if request.skip and request.user_id not in (None, access.user_id):
            return self._user_refused(access, app, ANOTHER_USER, Refused)
        missing = self._missing(access)
        if missing is not None:
            return self._user_refused(access, app, missing, Missing)
        return Leave(await self._server.accept_sign_in(challenge, access.user_id))

    async def consent(
        self, access: Access, challenge: str
    ) -> Leave | Refused | Missing | Ask:
        """The consent of an app, asked, or given at once when the person
        allowed the app before."""
        checked = await self._checked(access, challenge)
        if not isinstance(checked, _Checked):
            return checked
        if checked.skip:
            return Leave(await self._accept(challenge, checked))
        app = checked.app
        return Ask(
            app.id,
            app_name(app.name, app.id),
            tuple(app_hosts(app.redirects)),
            checked.audience,
        )

    async def decide(
        self, access: Access, challenge: str, allow: bool
    ) -> Leave | Refused | Missing:
        """The person's answer to the consent, checked again."""
        checked = await self._checked(access, challenge)
        if not isinstance(checked, _Checked):
            return checked
        app = checked.app
        named = app_name(app.name, app.id)
        by = Actor.of(access)
        if not allow:
            left = await self._server.refuse_consent(challenge, NOT_ALLOWED)
            self._activity.record(
                said.ConnectionDenied(by=by, app_id=app.id, app_name=named)
            )
            return Leave(left)
        left = await self._accept(challenge, checked)
        self._activity.record(
            said.ConnectionMade(
                by=by,
                app_id=app.id,
                app_name=named,
                hosts=tuple(app_hosts(app.redirects)),
            )
        )
        return Leave(left)

    async def _checked(
        self, access: Access, challenge: str
    ) -> _Checked | Refused | Missing:
        request = await self._server.consent(_given(challenge))
        app = request.app
        if request.user_id != access.user_id:
            return self._user_refused(access, app, ANOTHER_USER, Refused)
        why = app_refusal(app.redirects, frozenset(self._hosts()), self._loopback())
        if why is not None:
            await self._server.refuse_consent(challenge, why)
            return self._app_refused(access, app, why)
        missing = self._missing(access)
        if missing is not None:
            return self._user_refused(access, app, missing, Missing)
        audience = audience_for(request.resource, tuple(self._resources()))
        if audience is None:
            await self._server.refuse_consent(challenge, NO_AUDIENCE)
            return self._app_refused(access, app, NO_AUDIENCE)
        return _Checked(app, request.scopes, audience, request.skip)

    def _app_refused(self, access: Access, app: ConnectApp, why: str) -> Refused:
        self._activity.record(
            said.AppRefused(
                by=Actor.of(access),
                app_id=app.id,
                app_name=app_name(app.name, app.id),
                reason=why,
            )
        )
        return Refused(why)

    def _user_refused(
        self,
        access: Access,
        app: ConnectApp,
        what: str,
        answer: Callable[[str], Step],
    ) -> Step:
        self._activity.record(
            said.UserRefused(
                by=Actor.of(access),
                app_id=app.id,
                app_name=app_name(app.name, app.id),
                reason=what,
            )
        )
        return answer(what)

    async def _accept(self, challenge: str, checked: _Checked) -> str:
        return await self._server.accept_consent(
            challenge, checked.scopes, (checked.audience,)
        )

    def _missing(self, access: Access) -> str | None:
        try:
            user = self._users.get(access.user_id)
        except NotFoundError:
            return GONE
        return self._auth.connected.refusal(user)


def _given(challenge: str) -> str:
    """A challenge as a browser brought it: none is no request."""
    if not challenge:
        raise NotFoundError("the request is unknown or was used")
    return challenge
