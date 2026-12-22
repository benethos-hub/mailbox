"""Users, roles and tokens in SQL."""

from __future__ import annotations

import json
import string
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa

from benethos_mailbox_common.storage import dialect
from benethos_mailbox_common.storage import rows as table_rows

from ....common.clock import iso, parse_iso
from ...models import ApiToken, Grant, Role, User
from ..grants import GrantReader
from ..users import TokenCaller
from .schema import roles, tokens, users

if TYPE_CHECKING:
    from .database import Database


class SqlUserRepository(table_rows.SqlRows[User]):
    def __init__(self, db: Database, reader: GrantReader) -> None:
        super().__init__(
            db,
            users,
            "user",
            lambda row: _user(row, reader),
            order=[users.c.position],
        )

    def save(self, user: User) -> None:
        # A user saved again keeps its place.
        with self._db.connected() as conn:
            conn.execute(
                dialect.insert_or_update(
                    users,
                    ["id"],
                    [
                        "name",
                        "name_lower",
                        "roles",
                        "service",
                        "grants",
                        "disabled",
                        "ui_sign_in",
                        "attach_urls",
                        "description",
                    ],
                    conn.dialect,
                ).values(
                    id=user.id,
                    name=user.name,
                    name_lower=ascii_lower(user.name),
                    roles=json.dumps(user.roles),
                    service=json.dumps(user.service),
                    grants=_grants_json(user.grants),
                    disabled=int(user.disabled),
                    ui_sign_in=int(user.ui_sign_in),
                    attach_urls=json.dumps(user.attach_urls),
                    description=user.description,
                    position=table_rows.next_position(users),
                )
            )

    def set_attach_urls(self, user_id: str, urls: Sequence[str]) -> None:
        changed = table_rows.rows_changed(
            self._db,
            sa.update(users)
            .where(users.c.id == user_id)
            .values(attach_urls=json.dumps([*urls])),
        )
        if not changed:
            self.get(user_id)

    def count(self) -> int:
        with self._db.connected() as conn:
            counted: int = conn.execute(
                sa.select(sa.func.count()).select_from(users)
            ).scalar_one()
            return counted

    def zone_of(self, user_id: str) -> str | None:
        with self._db.connected() as conn:
            zone: str | None = conn.execute(
                sa.select(users.c.time_zone).where(users.c.id == user_id)
            ).scalar_one_or_none()
            return zone

    def set_zone(self, user_id: str, zone: str | None) -> None:
        changed = table_rows.rows_changed(
            self._db,
            sa.update(users).where(users.c.id == user_id).values(time_zone=zone),
        )
        if not changed:
            self.get(user_id)


_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def ascii_lower(name: str) -> str:
    """``name`` with the letters A to Z in lower case and every other
    character as it is, as ``lower()`` of SQLite folds it: the key that
    keeps two names apart in the unique index."""
    return name.translate(_ASCII_LOWER)


def _user(row: sa.RowMapping, reader: GrantReader) -> User:
    return User(
        id=row["id"],
        name=row["name"],
        roles=json.loads(row["roles"]),
        service=json.loads(row["service"]),
        grants=reader.read("user", row["id"], row["grants"]),
        disabled=bool(row["disabled"]),
        ui_sign_in=bool(row["ui_sign_in"]),
        attach_urls=json.loads(row["attach_urls"]),
        description=row["description"],
    )


class SqlRoleRepository(table_rows.SqlRows[Role]):
    def __init__(self, db: Database, reader: GrantReader) -> None:
        super().__init__(
            db,
            roles,
            "role",
            lambda row: _role(row, reader),
            order=[roles.c.position],
        )

    def save(self, role: Role) -> None:
        # A role saved again keeps its place.
        with self._db.connected() as conn:
            conn.execute(
                dialect.insert_or_update(
                    roles, ["id"], ["service", "grants"], conn.dialect
                ).values(
                    id=role.id,
                    service=json.dumps(role.service),
                    grants=_grants_json(role.grants),
                    position=table_rows.next_position(roles),
                )
            )


def _role(row: sa.RowMapping, reader: GrantReader) -> Role:
    return Role(
        id=row["id"],
        service=json.loads(row["service"]),
        grants=reader.read("role", row["id"], row["grants"]),
    )


class SqlTokenRepository:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._rows = table_rows.SqlRows(
            db, tokens, "token", _api_token, order=[tokens.c.created_at, tokens.c.id]
        )

    def list_for_user(self, user_id: str) -> list[ApiToken]:
        with self._db.connected() as conn:
            rows = conn.execute(
                sa.select(tokens)
                .where(tokens.c.user_id == user_id)
                .order_by(tokens.c.created_at, tokens.c.id)
            ).mappings()
            return [_api_token(row) for row in rows]

    def get(self, token_id: str) -> ApiToken:
        return self._rows.get(token_id)

    def find_by_hash(self, token_hash: str) -> ApiToken | None:
        with self._db.connected() as conn:
            row = (
                conn.execute(sa.select(tokens).where(tokens.c.token_hash == token_hash))
                .mappings()
                .first()
            )
        return None if row is None else _api_token(row)

    def save(self, token: ApiToken) -> None:
        # A token saved again keeps the time it was made.
        with self._db.connected() as conn:
            conn.execute(
                dialect.insert_or_update(
                    tokens,
                    ["id"],
                    [
                        "user_id",
                        "name",
                        "token_hash",
                        "expires_at",
                        "last_used_at",
                        "revoked_at",
                    ],
                    conn.dialect,
                ).values(
                    id=token.id,
                    user_id=token.user_id,
                    name=token.name,
                    token_hash=token.token_hash,
                    created_at=iso(token.created_at),
                    expires_at=iso(token.expires_at),
                    last_used_at=iso(token.last_used_at),
                    revoked_at=iso(token.revoked_at),
                )
            )

    def touch(self, token_id: str, when: datetime) -> None:
        table_rows.rows_changed(
            self._db,
            sa.update(tokens)
            .where(tokens.c.id == token_id)
            .values(last_used_at=iso(when)),
        )

    def delete_for_user(self, user_id: str) -> None:
        table_rows.rows_changed(
            self._db, sa.delete(tokens).where(tokens.c.user_id == user_id)
        )


class SqlCallerRepository:
    """A token, its user and the roles in one transaction: a call with a
    token reads them all, and on a server each transaction costs trips."""

    def __init__(self, db: Database, reader: GrantReader) -> None:
        self._db = db
        self._reader = reader

    def behind(self, token_hash: str) -> TokenCaller | None:
        with self._db.connected() as conn:
            row = (
                conn.execute(sa.select(tokens).where(tokens.c.token_hash == token_hash))
                .mappings()
                .first()
            )
            if row is None:
                return None
            token = _api_token(row)
            holder = (
                conn.execute(sa.select(users).where(users.c.id == token.user_id))
                .mappings()
                .first()
            )
            found = conn.execute(sa.select(roles).order_by(roles.c.position)).mappings()
            return TokenCaller(
                token,
                None if holder is None else _user(holder, self._reader),
                [_role(role, self._reader) for role in found],
            )


def _api_token(row: sa.RowMapping) -> ApiToken:
    return ApiToken(
        id=row["id"],
        user_id=row["user_id"],
        name=row["name"],
        token_hash=row["token_hash"],
        created_at=parse_iso(row["created_at"]),
        expires_at=parse_iso(row["expires_at"]),
        last_used_at=parse_iso(row["last_used_at"]),
        revoked_at=parse_iso(row["revoked_at"]),
    )


def _grants_json(grants: list[Grant]) -> str:
    return json.dumps([g.model_dump(mode="json") for g in grants])
