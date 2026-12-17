"""Rows a test of a revision writes before it and reads after it, the
same on SQLite and on PostgreSQL."""

from __future__ import annotations

import sqlalchemy as sa

from benethos_mailbox_service.data.storage.sql import revisions


def keys_at_27(conn: sa.Connection) -> None:
    """A database at schema 27 with an account and a key of it."""
    revisions.REVISIONS.upgrade(conn, 27)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO accounts (id, provider, email, status, settings)"
            " VALUES ('acc', 'imap', 'a@example.org', 'active', '{}')"
        )
        conn.exec_driver_sql(
            "INSERT INTO idempotency"
            " (account_id, user_id, key, operation, request_hash, result,"
            " created_at)"
            " VALUES ('acc', 'usr', 'k', 'send_message', 'h', '{}',"
            " '2026-12-17T12:00:00+00:00')"
        )


def keys_at_28(conn: sa.Connection) -> list[tuple[object, ...]]:
    """Schema 28 on it: the key kept, and one with no result written."""
    revisions.REVISIONS.upgrade(conn, 28)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO idempotency"
            " (account_id, user_id, key, operation, request_hash, created_at,"
            " send_id)"
            " VALUES ('acc', 'usr', 'k2', 'send_message', 'h',"
            " '2026-12-17T12:00:00+00:00', 'snd_1')"
        )
        return [
            tuple(row)
            for row in conn.exec_driver_sql(
                "SELECT key, result, send_id FROM idempotency ORDER BY key"
            )
        ]
