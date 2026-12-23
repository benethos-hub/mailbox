"""Passwords of users: the rules they meet, and hashing that does not
hold up the service (CONCEPT 7.5).

A hash takes most of a second on purpose. It runs in a worker thread,
and only a few at once, so a flood of sign-ins cannot take every thread
or all the memory.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TypeVar

import anyio

from ...common.clock import utc_now
from ...common.names import half_character
from ...data.secrets import PasswordHasher
from ...data.storage import PasswordRepository, StoredPassword
from ...errors import BadRequestError

MIN_LENGTH = 15
MAX_LENGTH = 256
# Hashes running at once. Each takes 32 MiB with the default cost.
AT_ONCE = 2

T = TypeVar("T")


class Passwords:
    def __init__(
        self,
        repository: PasswordRepository,
        hasher: PasswordHasher | None = None,
        clock: Callable[[], datetime] = utc_now,
        at_once: int = AT_ONCE,
    ) -> None:
        self._repository = repository
        self._hasher = hasher or PasswordHasher()
        self._clock = clock
        self._limiter = anyio.CapacityLimiter(at_once)

    @property
    def at_once(self) -> int:
        """How many hashes run at once. The others wait."""
        return int(self._limiter.total_tokens)

    def stored(self, user_id: str) -> StoredPassword | None:
        return self._repository.get(user_id)

    async def matches(self, user_id: str | None, password: str) -> bool:
        """Whether ``password`` is the user's now: ``checked``."""
        return await self.checked(user_id, password) is not None

    async def checked(
        self, user_id: str | None, password: str
    ) -> StoredPassword | None:
        """The stored password ``password`` is, None for a wrong one. For a
        user that does not exist or has no password the same work is done,
        so the answer takes as long either way. The work takes most of a
        second: a password changed or deleted meanwhile is not the one
        that was checked, so None as well."""
        stored = self._repository.get(user_id) if user_id is not None else None
        if user_id is None or stored is None:
            await self._run(self._hasher.verify_nothing, password)
            return None
        if not await self._run(self._hasher.verify, password, stored.hash):
            return None
        if self._hasher.needs_rehash(stored.hash):
            # Made with older parameters: made anew, nothing else changes.
            fresh = await self._run(self._hasher.hash, password)
            self._repository.rehash(user_id, stored.hash, fresh)
        now = self._repository.get(user_id)
        return now if now is not None and now.updated_at == stored.updated_at else None

    async def set(
        self, user_id: str, name: str, password: str, *, must_change: bool
    ) -> StoredPassword:
        """Checks the rules, then keeps the hash. The new time stamp ends
        the sessions signed in with the old password."""
        return self.keep(
            user_id, await self.hashed(password, name), must_change=must_change
        )

    async def hashed(self, password: str, name: str) -> str:
        """The hash of a new password, once it passes the rules. ``keep``
        stores it: the hashing waits, the storing does not, so it can go
        into a transaction with what goes with it."""
        check(password, name)
        return await self._run(self._hasher.hash, password)

    def keep(self, user_id: str, hashed: str, *, must_change: bool) -> StoredPassword:
        """Store a hash made by ``hashed``. The new time stamp ends the
        sessions signed in with the old password."""
        before = self._repository.get(user_id)
        stored = StoredPassword(
            hashed,
            must_change,
            self._clock(),
            before.last_sign_in_at if before is not None else None,
        )
        self._repository.set(user_id, stored)
        return stored

    def signed_in(self, user_id: str) -> datetime | None:
        """Notes a sign-in now. Returns the one before, if any."""
        before = self._repository.get(user_id)
        self._repository.signed_in(user_id, self._clock())
        return before.last_sign_in_at if before is not None else None

    def delete(self, user_id: str) -> None:
        self._repository.delete(user_id)

    async def _run(self, function: Callable[..., T], *args: str) -> T:
        return await anyio.to_thread.run_sync(function, *args, limiter=self._limiter)


def check(password: str, name: str) -> None:
    """NIST SP 800-63B for a password that is the only factor: long, any
    characters, no rules on character classes, not the user's own name.
    A refusal names the field ``new_password``."""
    field = "new_password"
    if len(password) < MIN_LENGTH:
        raise BadRequestError(
            f"a password needs at least {MIN_LENGTH} characters", field
        )
    if len(password) > MAX_LENGTH:
        raise BadRequestError(f"a password has at most {MAX_LENGTH} characters", field)
    if half_character(password):
        raise BadRequestError("a password must not hold half of a character", field)
    if password.strip().casefold() == name.strip().casefold():
        raise BadRequestError("a password must not be the user name", field)
