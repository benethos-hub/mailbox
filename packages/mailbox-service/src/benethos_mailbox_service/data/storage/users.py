"""Users, roles and API tokens of the service."""

from __future__ import annotations

import string
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from ...errors import ConflictError, NotFoundError
from ..models import ApiToken, Role, User
from .table import Table, TableRepository


class UserRepository(Protocol):
    def list(self) -> list[User]: ...

    def get(self, user_id: str) -> User: ...

    def save(self, user: User) -> None: ...

    def delete(self, user_id: str) -> None: ...

    def set_attach_urls(self, user_id: str, urls: Sequence[str]) -> None:
        """Set the user's own addresses alone, NotFoundError without the
        user. Nothing else of the user changes, and none is made."""
        ...

    def count(self) -> int: ...

    def zone_of(self, user_id: str) -> str | None:
        """The time zone the user chose for the UI, None for none."""
        ...

    def set_zone(self, user_id: str, zone: str | None) -> None:
        """Set the zone alone. Nothing else of the user changes."""
        ...


class RoleRepository(Protocol):
    def list(self) -> list[Role]: ...

    def get(self, role_id: str) -> Role: ...

    def save(self, role: Role) -> None: ...

    def delete(self, role_id: str) -> None: ...


class TokenRepository(Protocol):
    """``save`` adds or replaces a token as a whole. A hash is held by one
    token at most, a second one is a conflict."""

    def list_for_user(self, user_id: str) -> list[ApiToken]: ...

    def get(self, token_id: str) -> ApiToken: ...

    def find_by_hash(self, token_hash: str) -> ApiToken | None: ...

    def save(self, token: ApiToken) -> None: ...

    def touch(self, token_id: str, when: datetime) -> None:
        """Set ``last_used_at`` alone. Nothing else of the row changes, so
        a revocation saved meanwhile stays."""
        ...

    def delete_for_user(self, user_id: str) -> None: ...


@dataclass(frozen=True, slots=True)
class TokenCaller:
    """A token found by its hash, its user, None when the user is gone,
    and every role, as a call with the token needs them."""

    token: ApiToken
    user: User | None
    roles: list[Role]


class CallerRepository(Protocol):
    def behind(self, token_hash: str) -> TokenCaller | None:
        """The token of ``token_hash`` with its user and every role, read
        at once. None for an unknown hash."""
        ...


class CallerOfRepositories:
    """A caller asked of three repositories one after the other: for the
    storage in memory, and for a service built from single
    repositories."""

    def __init__(
        self, tokens: TokenRepository, users: UserRepository, roles: RoleRepository
    ) -> None:
        self._tokens = tokens
        self._users = users
        self._roles = roles

    def behind(self, token_hash: str) -> TokenCaller | None:
        token = self._tokens.find_by_hash(token_hash)
        if token is None:
            return None
        try:
            user: User | None = self._users.get(token.user_id)
        except NotFoundError:
            user = None
        return TokenCaller(token, user, self._roles.list())


# SQLite's NOCASE: ASCII letters alone.
_NOCASE = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


class InMemoryUserRepository(TableRepository[User]):
    def __init__(self) -> None:
        super().__init__("user")
        self._zones: dict[str, str] = {}

    def save(self, user: User) -> None:
        """A name is unique regardless of case, as the SQLite index keeps it."""
        name = user.name.translate(_NOCASE)
        if any(
            u.id != user.id and u.name.translate(_NOCASE) == name for u in self.list()
        ):
            raise ConflictError(f"a user named {user.name} exists")
        super().save(user)

    def set_attach_urls(self, user_id: str, urls: Sequence[str]) -> None:
        user = self.get(user_id)
        super().save(user.model_copy(update={"attach_urls": [*urls]}))

    def count(self) -> int:
        return len(self._rows)

    def delete(self, user_id: str) -> None:
        super().delete(user_id)
        self._zones.pop(user_id, None)

    def zone_of(self, user_id: str) -> str | None:
        return self._zones.get(user_id)

    def set_zone(self, user_id: str, zone: str | None) -> None:
        self.get(user_id)
        if zone is None:
            self._zones.pop(user_id, None)
        else:
            self._zones[user_id] = zone


class InMemoryRoleRepository(TableRepository[Role]):
    def __init__(self) -> None:
        super().__init__("role")


class InMemoryTokenRepository:
    def __init__(self) -> None:
        self._tokens: Table[ApiToken] = Table("token")

    def list_for_user(self, user_id: str) -> list[ApiToken]:
        return [t for t in self._tokens.list() if t.user_id == user_id]

    def get(self, token_id: str) -> ApiToken:
        return self._tokens.get(token_id)

    def find_by_hash(self, token_hash: str) -> ApiToken | None:
        return next(
            (t for t in self._tokens.list() if t.token_hash == token_hash), None
        )

    def save(self, token: ApiToken) -> None:
        other = self.find_by_hash(token.token_hash)
        if other is not None and other.id != token.id:
            raise ConflictError(f"token {other.id} has the same hash")
        self._tokens.put(token.id, token)

    def touch(self, token_id: str, when: datetime) -> None:
        token = self._tokens.get(token_id)
        self._tokens.put(token_id, token.model_copy(update={"last_used_at": when}))

    def delete_for_user(self, user_id: str) -> None:
        for token in self.list_for_user(user_id):
            self._tokens.delete(token.id)
