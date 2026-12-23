"""Who is calling: credentials to an ``Access``.

The web layer hands over what the caller presented, this module decides
whether it is valid and whose rights it carries. The API tokens
themselves are ``tokens``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ...common.bounded import ToldOnce
from ...common.clock import utc_now
from ...common.names import name_folded
from ...data.models import ApiToken, Role, SecondFactor, User
from ...data.secrets import Begun, Party
from ...data.storage import (
    CallerOfRepositories,
    CallerRepository,
    RoleRepository,
    TokenRepository,
    UserRepository,
)
from ...errors import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    SetupRequiredError,
    SignInOverError,
    UnauthorizedError,
)
from ..activity import PASSWORD, SERVICE, ActivityLog, Actor, someone
from ..activity import auth as said
from ..activity import users as users_said
from ..rights import Access, through_connection
from .connections import ConnectionAuth, ConnectionTokens, Held
from .factors import SecondFactors, Taken
from .lockouts import Lockouts
from .passwords import MAX_LENGTH, Passwords
from .proof import Answer, Proof
from .signin import MAX_NAME, SignedIn, SignInState, name_key, refusal_of
from .throttle import SignInThrottle
from .tokens import ApiTokens, IssuedToken, TokenState

WRONG = "wrong user name or password"
WRONG_CODE = "the code is not right"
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
        connect_second_factor: Callable[[], bool] = lambda: True,
        callers: CallerRepository | None = None,
    ) -> None:
        """``throttle`` slows down a client address that fails to sign
        in, ``names`` a user name, whatever the address. Without
        ``factors`` no user has a second factor. ``connections`` asks for
        the tokens of connected apps, None without an authorization
        server. ``connect_second_factor``: whether a connection needs a
        second factor of its user, asked at each call. ``callers`` reads
        a token, its user and the roles at once, the three repositories
        one after the other without it."""
        self._users = users
        self._roles = roles
        self._clock = clock
        self.passwords = passwords
        self.factors = factors
        self.activity = activity or ActivityLog(clock)
        self.lockouts = Lockouts(self.activity, throttle, names, clock)
        self._api_tokens = ApiTokens(
            tokens,
            users,
            clock,
            self.activity,
            callers or CallerOfRepositories(tokens, users, roles),
        )
        self.connections = connections
        self.connected = ConnectionAuth(
            connections,
            lockouts=self.lockouts,
            activity=self.activity,
            require_users=self._require_users,
            live_user=self._live_user,
            access=lambda user, source, held: self._access(
                user, source=source, connection=held
            ),
            password_held=lambda user_id: self.passwords.stored(user_id) is not None,
            has_factor=self.has_second_factor,
            needs_factor=connect_second_factor,
            clock=clock,
        )
        # The unknown rights already logged, per user and names.
        self._told_unknown: ToldOnce[tuple[str, frozenset[str]]] = ToldOnce()

    async def sign_in(self, name: str, password: str, *, source: str) -> SignedIn:
        """The user behind a name and a password. A wrong name, a wrong
        password and a disabled user answer alike, in the same time. The
        source and the name are slowed down after failures. A user with a
        second factor is not signed in yet: ``needs_code``, and
        ``sign_in_with_code`` next."""
        self._require_users()
        key = name_key(name)
        self.lockouts.check(source)
        self.lockouts.check_name(key)
        if len(password) > MAX_LENGTH or len(name) > MAX_NAME:
            # No password is that long: not worth a hash.
            self.lockouts.failed_sign_in(source, key, None)
            raise UnauthorizedError(WRONG)
        named = self.user_named(name)
        checked = await self.passwords.checked(named.id if named else None, password)
        # Asked again before anything is told: forms sent at once all pass
        # the brakes above, and wait here for their hash. Those past the
        # limit learn nothing of their password, right or wrong.
        self.lockouts.check(source)
        self.lockouts.check_name(key)
        # Read again: the check takes most of a second.
        user = self._stored_user(named.id) if named is not None else None
        stored = self.passwords.stored(user.id) if user is not None else None
        refused = refusal_of(user, checked is not None, stored is not None)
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
        self,
        user_id: str,
        code: str,
        *,
        source: str,
        stamp: datetime,
        answer: Answer | None = None,
    ) -> SignedIn:
        """The second step of a sign-in, after the password: a code of the
        user's app, one of its recovery codes, or the browser's ``answer``
        signed with one of its passkeys. A wrong one counts as a failed
        sign-in for the source and the name. ``stamp``: the one the first
        step answered. A password changed since ends the sign-in, before
        the code is looked at: ``SignInOverError``."""
        self.lockouts.check(source)
        user = self._live_user(user_id)
        stored = self.passwords.stored(user.id)
        if stored is None or stored.updated_at != stamp:
            raise SignInOverError("the password was changed: sign in again")
        key = name_key(user.name)
        self.lockouts.check_name(key)
        guessed = SecondFactors.of_an_app(code, answer)
        if guessed:
            self.lockouts.check_code(user)
        taken = (
            self.factors.check(user.id, code, answer)
            if self.factors is not None and len(code) <= MAX_CODE and user.ui_sign_in
            else None
        )
        if taken is None:
            self.lockouts.failed_sign_in(source, key, user)
            if guessed:
                self.lockouts.failed_code(user, someone(source))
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
        """Which devices of a second factor the user has, None without one."""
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
        factors = self.factors
        return factors.challenge(user_id, party) if factors is not None else None

    def device_removed(self, user_id: str) -> bool:
        """After a device went: whether it was the last. Its codes go then."""
        last = self.factors is not None and self.factors.removed(user_id)
        if last:
            self.lockouts.forget_codes(user_id)
        return last

    def remove_second_factor(self, user_id: str) -> None:
        """Every method, the recovery codes and the wait on wrong codes."""
        if self.factors is not None:
            self.factors.remove(user_id)
        self.lockouts.forget_codes(user_id)

    async def confirm(self, access: Access, password: str) -> datetime:
        """The signed-in user's password once more, before a step that
        hands out much. A wrong one counts against the user's name and the
        client address as a failed sign-in does. Answers the stamp of the
        password that was checked."""
        user = self._users.get(access.user_id)
        key = name_key(user.name)
        self.lockouts.check_caller(access, key)
        checked = (
            await self.passwords.checked(user.id, password)
            if len(password) <= MAX_LENGTH
            else None
        )
        # Again, as in ``sign_in``.
        self.lockouts.check_caller(access, key)
        if checked is None:
            self.lockouts.failed_caller(access, key, user)
            self.activity.record(said.ConfirmFailed(by=Actor.of(access)))
            raise BadRequestError("the password is not right")
        return checked.updated_at

    async def reconfirm(self, access: Access, proof: Proof) -> None:
        """The password once more, then a code or a passkey where the user
        has a second factor: before a step that hands out much or takes a
        factor away."""
        await self.confirm(access, proof.password)
        if self.has_second_factor(access.user_id):
            self.confirm_code(access, proof.code, proof.answer)

    def confirm_code(
        self, access: Access, code: str, answer: Answer | None = None
    ) -> None:
        """A code of the signed-in user's second factor, or the browser's
        ``answer`` signed with one of its passkeys, before a step that
        takes it away. A wrong one counts against the user's name and the
        client address as a wrong password does."""
        user = self._users.get(access.user_id)
        key = name_key(user.name)
        self.lockouts.check_caller(access, key)
        guessed = SecondFactors.of_an_app(code, answer)
        if guessed:
            self.lockouts.check_code(user)
        right = (
            self.factors is not None
            and len(code) <= MAX_CODE
            and self.factors.check(user.id, code, answer) is not None
        )
        if not right:
            self.lockouts.failed_caller(access, key, user)
            if guessed:
                self.lockouts.failed_code(user, Actor.of(access))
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
        """The user with this name, compared ``name_folded``. Of two stored
        before such names counted as one, the one spelled as ``name``."""
        wanted, spelled = name_folded(name), name.strip().casefold()
        found = [u for u in self._users.list() if name_folded(u.name) == wanted]
        exact = (u for u in found if u.name.strip().casefold() == spelled)
        return next(exact, found[0] if found else None)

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
        source. A token that leads to a user proves there is one, so the
        users are counted only where a call is refused: an installation
        without a user asks to be set up, and no failure counts."""
        if not presented:
            self._require_users()
            raise UnauthorizedError("missing bearer token")
        try:
            return self._access_for_token(presented, source)
        except UnauthorizedError:
            self._require_users()
            if source is not None:
                self.lockouts.check(source)
                self.lockouts.failed(source)
            raise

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

    def rights_after(self, access: Access) -> Callable[[], Access]:
        """Asked before a wait such as the one for a password, answers after
        it what the caller may do then: refused once it is gone or
        disabled. A caller no stored user stands behind keeps its rights."""
        stored = self._stored_user(access.user_id) is not None

        def now() -> Access:
            found = self.access_of(access.user_id) if stored else access
            if found is None:
                raise ForbiddenError("your rights changed meanwhile")
            return found

        return now

    def _stored_user(self, user_id: str) -> User | None:
        try:
            return self._users.get(user_id)
        except NotFoundError:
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
        return self._access(found.user, found.token, source, roles=found.roles)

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
        roles: list[Role] | None = None,
    ) -> Access:
        """What the user may do now, through its grants and its roles,
        with the token or the connection it came with. ``roles``: every
        role, read already, else read here."""
        if roles is None:
            roles = self._roles.list()
        held = {role.id: role for role in roles}
        credential, named = (
            (token.id, token.name)
            if token is not None
            else (through_connection(connection.app_id), connection.app_name)
            if connection is not None
            else (None, None)
        )
        access = Access.for_user(
            user,
            held,
            credential,
            credential_name=named,
            source=source,
            now=self._clock(),
            resources=connection.resources if connection is not None else (),
        )
        told = (user.id, access.unknown)
        if access.unknown and self._told_unknown.first(told):
            # Once per user and names, not on every request.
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
