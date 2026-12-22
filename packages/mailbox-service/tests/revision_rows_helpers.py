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


def links_at_28(conn: sa.Connection) -> None:
    """A database at schema 28 with a link an API token made."""
    revisions.REVISIONS.upgrade(conn, 28)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO accounts (id, provider, email, status, settings)"
            " VALUES ('acc', 'imap', 'a@example.org', 'active', '{}')"
        )
        conn.exec_driver_sql(
            "INSERT INTO users (id, name, roles, service, grants, disabled,"
            " ui_sign_in) VALUES ('usr', 'u', '[]', '[]', '[]', 0, 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO tokens (id, user_id, name, token_hash, created_at)"
            " VALUES ('tok', 'usr', 't', 'h', '2026-12-18T12:00:00+00:00')"
        )
        conn.exec_driver_sql(
            "INSERT INTO attachment_links (id, secret_hash, account_id,"
            " message_id, attachment_id, token_id, expires_at)"
            " VALUES ('lnk_t', 'h1', 'acc', 'm', 'a', 'tok',"
            " '2026-12-18T12:02:00+00:00')"
        )


def links_at_29(conn: sa.Connection) -> list[tuple[object, ...]]:
    """Schema 29 on it: the link kept, and one of a connection beside it."""
    revisions.REVISIONS.upgrade(conn, 29)
    with conn.begin():
        conn.exec_driver_sql(
            "INSERT INTO attachment_links (id, secret_hash, account_id,"
            " message_id, attachment_id, expires_at, user_id, connection)"
            " VALUES ('lnk_c', 'h2', 'acc', 'm', 'a',"
            " '2026-12-18T12:02:00+00:00', 'usr', 'app-1')"
        )
        found = [
            tuple(row)
            for row in conn.exec_driver_sql(
                "SELECT id, token_id, user_id, connection FROM attachment_links"
                " ORDER BY id"
            )
        ]
    return found


# What ``users_kept_from_28`` reads on every storage: the user with an
# empty list and no description, the token, and where the settings of an
# installation in use come from.
USERS_KEPT = (("usr", "u", "[]", None), "tok", "configuration")


def users_kept_from_28(conn: sa.Connection) -> tuple[object, ...]:
    """A database at schema 28 with a user and its token, brought to the
    newest schema."""
    links_at_28(conn)
    revisions.REVISIONS.upgrade(conn, revisions.SCHEMA_VERSION)
    with conn.begin():
        [user] = conn.exec_driver_sql(
            "SELECT id, name, attach_urls, description FROM users"
        ).all()
        token = conn.exec_driver_sql("SELECT id FROM tokens").scalar()
        source = conn.exec_driver_sql(
            "SELECT value FROM meta WHERE key = 'settings_source'"
        ).scalar()
    return tuple(user), token, source
