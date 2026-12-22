"""API tokens: issued, revoked, their state, and the one a caller
presented checked.

A token is handed out once and kept as its digest only. What the token's
user may do is ``AuthService``'s to decide.
"""

from __future__ import annotations

import secrets
import string
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from benethos_mailbox_common.values import secret

from ...data.models import ApiToken, Role, User
from ...data.storage import (
    CallerRepository,
    TokenRepository,
    UserRepository,
)
from ...errors import BadRequestError, NotFoundError, UnauthorizedError
from ..activity import ActivityLog, someone
from ..activity import auth as said

TOKEN_PREFIX = "mbx_"
_ALPHABET = string.ascii_letters + string.digits
# 64 characters of base62 carry a little over 380 bits.
_TOKEN_LENGTH = 64
# Ten years: every token that ends ends by then. One without an end has none.
MAX_TOKEN_DAYS = 3650
# A token's last use is written at most this often: a note on every call
# would make every call a write to the storage.
LAST_USE_EVERY = timedelta(seconds=30)

TokenState = Literal["active", "expired", "revoked"]


@dataclass(frozen=True, slots=True)
class IssuedToken:
    """A new token: its record, and the token itself, shown once."""

    token: ApiToken
    plain: str


@dataclass(frozen=True, slots=True)
class Presented:
    """A token a caller presented, and its user. ``roles``: every role,
    read with them, None where they were not read."""

    token: ApiToken
    user: User
    roles: list[Role] | None = None


def is_api_token(presented: str) -> bool:
    """Whether ``presented`` has the form of an API token. Any other
    bearer may be the token of a connection (CONCEPT 7.9)."""
    return presented.startswith(TOKEN_PREFIX)


def _use_due(last: datetime | None, now: datetime) -> bool:
    """Whether a token's use is to be noted: never noted, noted long
    enough ago, or noted after ``now``, as after a clock set back."""
    return last is None or last > now or now - last >= LAST_USE_EVERY


def hash_token(token: str) -> str:
    return secret.digest(token)


def new_token() -> str:
    return TOKEN_PREFIX + "".join(
        secrets.choice(_ALPHABET) for _ in range(_TOKEN_LENGTH)
    )


class ApiTokens:
    """The tokens of the repository, judged by ``clock``. A token refused
    for its state or its user is told to ``activity``."""

    def __init__(
        self,
        tokens: TokenRepository,
        users: UserRepository,
        clock: Callable[[], datetime],
        activity: ActivityLog,
        callers: CallerRepository,
    ) -> None:
        self._tokens = tokens
        self._users = users
        self._callers = callers
        self._clock = clock
        self._activity = activity

    def issue(
        self, user_id: str, name: str, expires_at: datetime | None = None
    ) -> IssuedToken:
        """A new token for a user. The plain token is returned once only."""
        self._users.get(user_id)
        if expires_at is not None and expires_at.utcoffset() is None:
            raise BadRequestError("expires_at needs a time zone", "expires_at")
        if expires_at is not None and expires_at <= self._clock():
            raise BadRequestError("the token would be expired already", "expires_at")
        if expires_at is not None and expires_at > self._clock() + timedelta(
            days=MAX_TOKEN_DAYS
        ):
            raise BadRequestError(
                f"a token lasts at most {MAX_TOKEN_DAYS} days", "expires_at"
            )
        plain = new_token()
        token = ApiToken(
            id=secret.new_id("tok"),
            user_id=user_id,
            name=name,
            token_hash=hash_token(plain),
            created_at=self._clock(),
            expires_at=expires_at,
        )
        self._tokens.save(token)
        return IssuedToken(token, plain)

    def revoke(self, token_id: str) -> ApiToken:
        token = self._tokens.get(token_id)
        if token.revoked_at is None:
            token = token.model_copy(update={"revoked_at": self._clock()})
            self._tokens.save(token)
        return token

    def state_of(self, token: ApiToken) -> TokenState:
        if token.revoked_at is not None:
            return "revoked"
        if token.expires_at is not None and token.expires_at <= self._clock():
            return "expired"
        return "active"

    def presented(self, presented: str, source: str | None) -> Presented:
        """The token a caller presented and its user, the token's use
        noted at most every ``LAST_USE_EVERY``. ``UnauthorizedError`` for
        an unknown, revoked or expired token, or one whose user is gone
        or disabled."""
        found = self._callers.behind(hash_token(presented))
        if found is None:
            raise UnauthorizedError("invalid or revoked token")
        token = found.token
        if self.state_of(token) == "revoked":
            self._refused(token, source, "it is revoked")
            raise UnauthorizedError("invalid or revoked token")
        if self.state_of(token) == "expired":
            self._refused(token, source, "it expired")
            raise UnauthorizedError("token expired")
        now = self._clock()
        user = found.user
        if user is None:
            raise UnauthorizedError("invalid or revoked token")
        if user.disabled:
            self._refused(token, source, "its user is disabled")
            raise UnauthorizedError("user is disabled")
        if _use_due(token.last_used_at, now):
            self._tokens.touch(token.id, now)
        return Presented(token, user, found.roles)

    def holder(self, token_id: str) -> Presented | None:
        """A token by its id and its user, while both may act. None for a
        token unknown, revoked or expired, or one whose user is gone or
        disabled. Nothing is noted: the token itself was not presented."""
        try:
            token = self._tokens.get(token_id)
            user = self._users.get(token.user_id)
        except NotFoundError:
            return None
        if self.state_of(token) != "active" or user.disabled:
            return None
        return Presented(token, user)

    def _refused(self, token: ApiToken, source: str | None, reason: str) -> None:
        self._activity.record(
            said.TokenRefused(
                by=someone(source),
                token_id=token.id,
                token_name=token.name,
                user_id=token.user_id,
                reason=reason,
            )
        )
