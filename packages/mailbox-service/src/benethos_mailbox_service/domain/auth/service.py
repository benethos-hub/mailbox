"""Who is calling: credentials to an ``Access``.

The web layer hands over what the caller presented, this module decides
whether it is valid and whose rights it carries. The API tokens
themselves are ``tokens``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ...common.clock import utc_now
from ...data.models import ApiToken, SecondFactor, User
from ...data.secrets import Begun, Party
from ...data.storage import RoleRepository, TokenRepository, UserRepository
from ...errors import (
    BadRequestError,
    NotFoundError,
    SetupRequiredError,
    UnauthorizedError,
)
from ..activity import PASSWORD, SERVICE, ActivityLog, Actor, someone
from ..activity import auth as said
from ..activity import users as users_said
from ..rights import CONNECTION, Access
from .connections import (
    MAY_NOT_CONNECT,
    REFUSED,
    ConnectionRefusedError,
    ConnectionTokens,
    Held,
    refusal,
)
from .factors import SecondFactors, Taken
from .lockouts import Lockouts
from .passkeys import Answer
from .passwords import MAX_LENGTH, Passwords
from .signin import SignedIn, SignInState
from .throttle import SignInThrottle
from .tokens import ApiTokens, IssuedToken, TokenState

WRONG = "wrong user name or password"
WRONG_CODE = "the code is not right"
MAX_NAME = 200
# Longer than any code or recovery code, with room for spaces.
MAX_CODE = 40
# How the audit names a sign-in with a second factor.
WITH_FACTOR = {
    "totp": "password+totp",
    "passkey": "password+passkey",
    "recovery": "password+recovery",
}


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        roles: RoleRepository,
        tokens: TokenRepository,
        passwords: Passwords,
        clock: Callable[[], datetime] = utc_now,
        throttle: SignInThrottle | None = None,
        names: SignInThrottle | None = None,
        activity: ActivityLog | None = None,
        factors: SecondFactors | None = None,
        connections: ConnectionTokens | None = None,
        connect_second_factor: bool = True,
    ) -> None:
        """``throttle`` slows down a client address that fails to sign
        in, ``names`` a user name, whatever the address. Without
        ``factors`` no user has a second factor. ``connections`` asks for
        the tokens of connected apps, None without an authorization
        server. ``connect_second_factor``: whether a connection needs a
        second factor of its user."""
        self._users = users
        self._roles = roles
        self._clock = clock
        self.passwords = passwords
        self.factors = factors
        self.activity = activity or ActivityLog(clock)
        self.lockouts = Lockouts(self.activity, throttle, names, clock)
        self._api_tokens = ApiTokens(tokens, users, clock, self.activity)
        self.connections = connections
        self._connect_factor = connect_second_factor
        # The unknown rights already logged, per user and names.
        self._told_unknown: set[tuple[str, frozenset[str]]] = set()

    async def sign_in(self, name: str, password: str, *, source: str) -> SignedIn:
        """The user behind a name and a password. A wrong name, a wrong
        password and a disabled user answer alike, in the same time. The
        source and the name are slowed down after failures. A user with a
        second factor is not signed in yet: ``needs_code``, and
        ``sign_in_with_code`` next."""
        self._require_users()
        key = _name_key(name)
        self.lockouts.check(source)
        self.lockouts.check_name(key)
        if len(password) > MAX_LENGTH or len(name) > MAX_NAME:
            # No password is that long: not worth a hash.
            self.lockouts.failed_sign_in(source, key, None)
            raise UnauthorizedError(WRONG)
        user = self.user_named(name)
        matched = await self.passwords.matches(user.id if user else None, password)
        stored = self.passwords.stored(user.id) if user is not None else None
        refused = _refused(user, matched, stored is not None)
        if user is None or stored is None or refused is not None:
            self.lockouts.failed_sign_in(source, key, user)
            # The name only when it is a user's: a password typed into the
            # name field must not end up in the log.
            self.activity.record(
                said.UiSignInFailed(
                    by=someone(source),
                    user=user,
                    reason=refused or "the name is no user's",
                )
            )
            raise UnauthorizedError(WRONG)
        if self.factor_stamp(user.id) is not None:
            # The failures counted so far stay until the code is right.
            return SignedIn(
                user.id, stored.must_change, stored.updated_at, needs_code=True
            )
        return self._signed_in(user, key, source, PASSWORD)

    def sign_in_with_code(
        self, user_id: str, code: str, *, source: str, answer: Answer | None = None
    ) -> SignedIn:
        """The second step of a sign-in, after the password: a code of the
        user's app, one of its recovery codes, or the browser's ``answer``
        signed with one of its passkeys. A wrong one counts as a failed
        sign-in for the source and the name."""
        self.lockouts.check(source)
        user = self._live_user(user_id)
        key = _name_key(user.name)
        self.lockouts.check_name(key)
        taken = (
            self.factors.check(user.id, code, answer)
            if self.factors is not None and len(code) <= MAX_CODE and user.ui_sign_in
            else None
        )
        if taken is None:
            self.lockouts.failed_sign_in(source, key, user)
            self.activity.record(said.CodeFailed(by=someone(source), user=user))
            raise UnauthorizedError(WRONG_CODE)
        return self._signed_in(user, key, source, PASSWORD, taken)

    def _signed_in(
        self,
        user: User,
        key: str,
        source: str,
        credential: str,
        taken: Taken | None = None,
    ) -> SignedIn:
        """A sign-in that passed every step: the brakes cleared, the time
        stored, the audit told."""
        stored = self.passwords.stored(user.id)
        if stored is None:
            raise UnauthorizedError(WRONG)
        self.lockouts.succeeded(source, key)
        if taken is not None:
            credential = WITH_FACTOR[taken.kind]
        by = Actor.signed_in(user.name, user.id, source, credential)
        with self.activity.atomic():
            previous = self.passwords.signed_in(user.id)
            device = taken.device if taken is not None else None
            passkey = taken is not None and taken.kind == "passkey"
            self.activity.record(said.UiSignIn(by=by, device=device, passkey=passkey))
            if taken is not None and taken.kind == "recovery" and self.factors:
                left = self.factors.codes_left(user.id)
                self.activity.record(said.RecoveryCodeUsed(by=by, left=left))
        return SignedIn(
            user.id,
            stored.must_change,
            stored.updated_at,
            previous,
            factor=self.factor_stamp(user.id),
        )

    def factor_stamp(self, user_id: str) -> str | None:
        """Which devices of a second factor the user has, None without
        one."""
        return self.factors.stamp(user_id) if self.factors is not None else None

    def has_second_factor(self, user_id: str) -> bool:
        """Whether the user has a device of any method."""
        return self.factors is not None and self.factors.has(user_id)

    def factor_state(self, user_id: str) -> SecondFactor | None:
        """The user's devices of each method and its recovery codes left,
        None where the service keeps no second factor."""
        return self.factors.state(user_id) if self.factors is not None else None

    def factor_challenge(self, user_id: str, party: Party) -> Begun | None:
        """The options to sign with one of the user's passkeys at
        ``party``, None for a user without one."""
        if self.factors is None:
            return None
        return self.factors.challenge(user_id, party)

    def remove_second_factor(self, user_id: str) -> None:
        """Every method of the user and its recovery codes."""
        if self.factors is not None:
            self.factors.remove(user_id)

    async def confirm(self, access: Access, password: str) -> None:
        """The signed-in user's password once more, before a step that
        hands out much. A wrong one counts against the user's name and the
        client address as a failed sign-in does."""
        user = self._users.get(access.user_id)
        key = _name_key(user.name)
        self.lockouts.check_caller(access, key)
        matched = len(password) <= MAX_LENGTH and await self.passwords.matches(
            user.id, password
        )
        if not matched:
            self.lockouts.failed_caller(access, key, user)
            self.activity.record(said.ConfirmFailed(by=Actor.of(access)))
            raise BadRequestError("the password is not right")

    async def reconfirm(
        self,
        access: Access,
        password: str,
        code: str = "",
        answer: Answer | None = None,
    ) -> None:
        """The password once more, then a code or a passkey where the user
        has a second factor: before a step that hands out much or takes a
        factor away."""
        await self.confirm(access, password)
        if self.has_second_factor(access.user_id):
            self.confirm_code(access, code, answer)

    def confirm_code(
        self, access: Access, code: str, answer: Answer | None = None
    ) -> None:
        """A code of the signed-in user's second factor, or the browser's
        ``answer`` signed with one of its passkeys, before a step that
        takes it away. A wrong one counts against the user's name and the
        client address as a wrong password does."""
        user = self._users.get(access.user_id)
        key = _name_key(user.name)
        self.lockouts.check_caller(access, key)
        right = (
            self.factors is not None
            and len(code) <= MAX_CODE
            and self.factors.check(user.id, code, answer) is not None
        )
        if not right:
            self.lockouts.failed_caller(access, key, user)
            self.activity.record(said.ConfirmFailed(by=Actor.of(access), what="code"))
            raise BadRequestError(WRONG_CODE)

    def session_access(
        self,
        user_id: str,
        stamp: datetime,
        *,
        factor: str | None = None,
        source: str | None = None,
    ) -> Access:
        """What the user of a UI session may do now. Raises when the user
        is gone or disabled, or its password or its second factor changed
        since the sign-in: ``stamp`` and ``factor`` are those of the
        sign-in. ``source`` is the client address of the request."""
        user = self._live_user(user_id)
        if not user.ui_sign_in:
            raise UnauthorizedError("the user signs in to the API only")
        stored = self.passwords.stored(user_id)
        if stored is None or stored.updated_at != stamp:
            raise UnauthorizedError("the password changed: sign in again")
        if self.factor_stamp(user_id) != factor:
            raise UnauthorizedError("the second factor changed: sign in again")
        return self._access(user, source=source)

    def user_named(self, name: str) -> User | None:
        """The user with this name, regardless of case."""
        wanted = name.strip().casefold()
        return next(
            (u for u in self._users.list() if u.name.strip().casefold() == wanted),
            None,
        )

    def authenticate(
        self, presented: str | None, *, source: str | None = None
    ) -> Access:
        """Whose rights ``presented`` carries. With a ``source``, the client
        address of the request, guessing is slowed down: a wrong token
        counts a failure of the source, and a source that failed too often
        is refused (``RateLimitedError``) instead of told that its token
        is wrong. A valid token passes whatever its source did, and clears
        nothing: a token cannot be guessed, and a lockout of an address
        many clients share must not stop the ones with a valid token. A
        request that carries a session the service made itself passes no
        source."""
        self._require_users()
        if not presented:
            raise UnauthorizedError("missing bearer token")
        try:
            return self._access_for_token(presented, source)
        except UnauthorizedError:
            if source is not None:
                self.lockouts.check(source)
                self.lockouts.failed(source)
            raise

    async def authenticate_connection(
        self, presented: str, *, source: str | None = None
    ) -> Access:
        """Whose rights the token of a connection carries (CONCEPT 7.9),
        refused and counted against ``source`` as a wrong API token is.
        The authorization server away raises its own error, and nothing
        counts."""
        self._require_users()
        try:
            if self.connections is None:
                raise UnauthorizedError(REFUSED)
            held = await self.connections.checked(presented)
            access = self.connection_access(held.user_id, held, source)
            if access is None:
                raise ConnectionRefusedError(MAY_NOT_CONNECT, held.app_id, held.user_id)
        except UnauthorizedError as exc:
            if isinstance(exc, ConnectionRefusedError):
                self.activity.record(
                    said.ConnectionRefused(
                        by=someone(source),
                        app_id=exc.app_id,
                        user_id=exc.user_id,
                        reason=exc.reason,
                    )
                )
            if source is not None:
                self.lockouts.check(source)
                self.lockouts.failed(source)
            raise
        return access

    def connection_access(
        self, user_id: str, connection: Held | str, source: str | None = None
    ) -> Access | None:
        """What the user of a connection may do now, as long as the user
        could make the connection now, None else. ``connection`` is what
        the authorization server answered, or the credential of work the
        connection left to be done, such as a send in the outbox. Asks no
        server."""
        try:
            user = self._live_user(user_id)
        except UnauthorizedError:
            return None
        if self.connect_refusal(user) is not None:
            return None
        if isinstance(connection, str):
            app_id = connection.removeprefix(CONNECTION)
            connection = Held(user_id, app_id, app_id, self._clock())
        return self._access(user, source=source, connection=connection)

    def connect_refusal(self, user: User) -> str | None:
        """What keeps ``user`` from a connection now, None when nothing
        does (``connections.refusal``)."""
        return refusal(
            user,
            has_password=self.passwords.stored(user.id) is not None,
            has_factor=self.has_second_factor(user.id),
            needs_factor=self._connect_factor,
        )

    def token_access(self, token_id: str, source: str) -> Access | None:
        """What the user of a token may do now, for a request that brings
        what the token made, such as a link, instead of the token. None
        when the token is unknown, revoked or expired, or its user is gone
        or disabled. ``source`` is the client address of the request."""
        found = self._api_tokens.holder(token_id)
        if found is None:
            return None
        return self._access(found.user, found.token, source)

    def access_of(self, user_id: str) -> Access | None:
        """What a user may do now, for work done on its behalf outside a
        request, such as a webhook. None for a user that is gone or
        disabled."""
        try:
            return self._access(self._live_user(user_id))
        except UnauthorizedError:
            return None

    def issue_token(
        self, user_id: str, name: str, expires_at: datetime | None = None
    ) -> IssuedToken:
        """A new token for a user. The plain token is returned once only."""
        return self._api_tokens.issue(user_id, name, expires_at)

    def revoke_token(self, token_id: str) -> ApiToken:
        return self._api_tokens.revoke(token_id)

    def state_of(self, token: ApiToken) -> TokenState:
        return self._api_tokens.state_of(token)

    def sign_in_state(self, user_id: str) -> SignInState:
        stored = self.passwords.stored(user_id)
        factor = self.factor_stamp(user_id) is not None
        if stored is None:
            return SignInState(False, False, None, factor)
        return SignInState(True, stored.must_change, stored.last_sign_in_at, factor)

    def _live_user(self, user_id: str) -> User:
        """The user, ``UnauthorizedError`` when it is gone or disabled."""
        try:
            user = self._users.get(user_id)
        except NotFoundError:
            raise UnauthorizedError("the user no longer exists") from None
        if user.disabled:
            raise UnauthorizedError("user is disabled")
        return user

    def _access_for_token(self, presented: str, source: str | None) -> Access:
        found = self._api_tokens.presented(presented, source)
        return self._access(found.user, found.token, source)

    def sessions_ended(
        self, user_id: str, *, source: str, ended: int, limit: int
    ) -> None:
        """A sign-in ended the oldest sessions of its user, which holds
        ``limit`` at most. The web layer ends them, this logs it."""
        user = self._users.get(user_id)
        by = Actor.signed_in(user.name, user.id, source)
        self.activity.record(said.SessionEvicted(by=by, ended=ended, limit=limit))

    def sign_out(self, access: Access) -> None:
        """The session of the UI ends. The web layer drops it, this logs it."""
        self.activity.record(said.SignedOut(by=Actor.of(access)))

    def _access(
        self,
        user: User,
        token: ApiToken | None = None,
        source: str | None = None,
        connection: Held | None = None,
    ) -> Access:
        """What the user may do now, through its grants and its roles,
        with the token or the connection it came with."""
        roles = {role.id: role for role in self._roles.list()}
        credential, named = (
            (token.id, token.name)
            if token is not None
            else (CONNECTION + connection.app_id, connection.app_name)
            if connection is not None
            else (None, None)
        )
        access = Access.for_user(
            user,
            roles,
            credential,
            credential_name=named,
            source=source,
            now=self._clock(),
            resources=connection.resources if connection is not None else (),
        )
        told = (user.id, access.unknown)
        if access.unknown and told not in self._told_unknown:
            # Once per user and names, not on every request.
            self._told_unknown.add(told)
            self.activity.record(
                users_said.UnknownRights(
                    by=SERVICE, user=user, names=tuple(sorted(access.unknown))
                )
            )
        return access

    def _require_users(self) -> None:
        if self._users.count() == 0:
            raise SetupRequiredError(
                "no user exists: run `benethos-mailbox-service users create-admin`"
            )


def _name_key(name: str) -> str:
    """A name as the throttle counts it: regardless of case and of the
    spaces around it, and not longer than a name can be."""
    return name.strip().casefold()[:MAX_NAME]


def _refused(user: User | None, matched: bool, has_password: bool) -> str | None:
    """Why a sign-in of a known user fails, for the log. None when it
    passes."""
    if user is None:
        return None
    if user.disabled:
        return "the user is disabled"
    if not user.ui_sign_in:
        return "an API user"
    if not has_password:
        return "the user has no password"
    if not matched:
        return "a wrong password"
    return None
