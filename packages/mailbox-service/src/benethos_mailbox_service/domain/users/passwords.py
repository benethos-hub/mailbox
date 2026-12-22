"""The passwords of users who sign in to the UI: one's own changed with
the current one and the second factor, another's set within the
caller's rights, a one-time password made by the service."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from benethos_mailbox_common.values import secret

from ...data.models import User
from ...data.storage import UserRepository
from ...errors import BadRequestError, ConflictError, NotFoundError
from ..activity import HOST, ActivityLog, Actor
from ..activity import users as said
from ..auth import Answer, AuthService, SignInState
from ..rights import Access
from .rules import UserRules

# A one-time password of 18 random bytes: 24 characters, 144 bits.
ONE_TIME_BYTES = 18


@dataclass(frozen=True, slots=True)
class OneTimePassword:
    """A user and the one-time password set for it, shown once."""

    user: User
    password: str


class PasswordService:
    def __init__(
        self,
        users: UserRepository,
        auth: AuthService,
        rules: UserRules,
        activity: ActivityLog,
    ) -> None:
        self._users = users
        self._auth = auth
        self._rules = rules
        self._activity = activity

    def sign_in_state(self, user: User) -> SignInState:
        """Whether the user has a password, must change it, and when it
        last signed in to the UI. For a user the caller has read already,
        as ``token_state`` is for a token."""
        return self._auth.sign_in_state(user.id)

    def needs_code(self, access: Access) -> bool:
        """Whether changing the caller's own password asks for its second
        factor: when it has one, unless the password is one to change at
        this sign-in, whose step after the password asked for it."""
        if not self._auth.has_second_factor(access.user_id):
            return False
        return not self._auth.sign_in_state(access.user_id).must_change

    async def change_password(
        self,
        access: Access,
        current: str,
        new: str,
        code: str = "",
        answer: Answer | None = None,
    ) -> datetime:
        """The caller's own password, with the current one, and with a
        second factor a code of it or the browser's ``answer`` signed
        with one of its passkeys (``needs_code``). Returns the new stamp,
        which keeps the caller's session and ends its others. A wrong
        current password or code counts as a failed confirmation. The
        code is checked last, so a new password the rules refuse uses up
        no recovery code."""
        user = self._users.get(access.user_id)
        try:
            checked = await self._auth.confirm(access, current)
        except BadRequestError:
            raise BadRequestError("the current password is not right") from None
        if new == current:
            raise BadRequestError("the new password is the current one")
        hashed = await self._auth.passwords.hashed(new, user.name)
        self._require_unchanged(user, checked)
        if self.needs_code(access):
            self._auth.confirm_code(access, code, answer)
        with self._activity.atomic():
            stored = self._auth.passwords.keep(user.id, hashed, must_change=False)
            self._activity.record(said.PasswordChanged(by=Actor.of(access)))
        self._auth.lockouts.forget_codes(user.id)
        return stored.updated_at

    async def set_password(
        self, access: Access, user_id: str, new: str | None = None
    ) -> str | None:
        """Another user's password, within the caller's rights: whoever sets
        it can sign in as that user. Without ``new`` the service makes a
        one-time password and returns it, to be shown once. Either must be
        changed at the next sign-in."""
        password = await self._forced(access, user_id, new)
        return password if new is None else None

    async def one_time_password(self, access: Access, user_id: str) -> str:
        """``set_password`` without a password: the one the service made."""
        return await self._forced(access, user_id, None)

    async def reset_password(self, name: str) -> OneTimePassword:
        """A new one-time password for the user of this name, to be changed
        at the next sign-in. For the command line on the host only, when
        nobody who could set it can sign in: it checks no caller. An API
        user may sign in to the UI from now on."""
        user = self._auth.user_named(name)
        if user is None:
            raise NotFoundError(f"no user is named {name}")
        if not user.ui_sign_in:
            user = user.model_copy(update={"ui_sign_in": True})
            with self._activity.atomic():
                self._users.save(user)
                self._activity.record(said.UiSignInAllowed(by=HOST, user=user))
        return OneTimePassword(user, await self.one_time(user))

    async def one_time(self, user: User) -> str:
        """A one-time password the host set, e.g. for a new administrator."""
        return await self._force(
            user.name, lambda: self._users.get(user.id), None, HOST
        )

    async def _forced(self, access: Access, user_id: str, new: str | None) -> str:
        """``_force`` within the caller's rights, asked once more after the
        hash, which takes most of a second."""
        name = self._settable(access, user_id).name
        rights = self._auth.rights_after(access)
        return await self._force(
            name,
            lambda: self._settable(rights(), user_id),
            new,
            Actor.of(access),
        )

    async def _force(
        self, name: str, reached: Callable[[], User], new: str | None, by: Actor
    ) -> str:
        """A password the user must change at its next sign-in: ``new``, or
        without it a random one, to be shown once. Returns the one set.
        ``reached`` answers the user after the hash, or refuses: one deleted
        or made an API user meanwhile gets no password."""
        password = secret.token(ONE_TIME_BYTES) if new is None else new
        hashed = await self._auth.passwords.hashed(password, name)
        user = reached()
        with self._activity.atomic():
            self._auth.passwords.keep(user.id, hashed, must_change=True)
            self._activity.record(
                said.PasswordSet(by=by, user=user, one_time=new is None)
            )
        # Whoever guessed codes knew the password before.
        self._auth.lockouts.forget_codes(user.id)
        return password

    def _require_unchanged(self, user: User, checked: datetime) -> None:
        """The password is still the one of ``checked``, the stamp the
        current one was held to. A one-time password an administrator made
        since stays, with its change at the next sign-in."""
        stored = self._auth.passwords.stored(user.id)
        if stored is None or stored.updated_at != checked:
            raise ConflictError(
                "your password was set anew meanwhile: sign in with the new one"
            )

    def _settable(self, access: Access, user_id: str) -> User:
        """The user whose password the caller may set."""
        user = self._rules.managed(access, "set_password", user_id)
        if user_id == access.user_id:
            raise ConflictError("change your own password with the current one")
        if not user.ui_sign_in:
            raise ConflictError(
                f"{user.name} is an API user: switch on its UI sign-in first"
            )
        return user
