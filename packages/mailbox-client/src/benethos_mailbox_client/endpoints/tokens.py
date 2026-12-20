"""The API tokens of a user: listed, made and revoked, read into
``Token`` and ``NewToken``. The apps a user connected: listed and
ended, read into ``ConnectedApp``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..calls import Call, given, nothing, path
from ..models import ConnectedApp, NewToken, Paged, Secret, Token
from .readings import listed, maybe_time, paged, time


def list_tokens(user_id: str) -> Call[list[Token]]:
    return Call("GET", path("users", user_id, "tokens"), listed(token))


def create_token(
    user_id: str, name: str, expires_at: datetime | None = None
) -> Call[NewToken]:
    """A token for the API and the MCP server, valid until ``expires_at``,
    a time with its zone, or without it for good. Its secret comes back
    this once."""
    return Call(
        "POST",
        path("users", user_id, "tokens"),
        lambda found: NewToken(token=token(found), secret=Secret(str(found["token"]))),
        json=given(
            {"name": name, "expires_at": expires_at.isoformat() if expires_at else None}
        ),
    )


def revoke_token(user_id: str, token_id: str) -> Call[None]:
    """Whoever uses the token is locked out at once."""
    return Call("DELETE", path("users", user_id, "tokens", token_id), nothing)


def list_connections(
    user_id: str, *, limit: int | None = None, cursor: str | None = None
) -> Call[Paged[ConnectedApp]]:
    """The apps the user connected, by name. Not found while the service
    names no authorization server."""
    return Call(
        "GET",
        path("users", user_id, "connections"),
        paged(connection),
        params=given({"limit": limit, "cursor": cursor}),
    )


def end_connection(user_id: str, app_id: str) -> Call[None]:
    """The app's tokens are refused at once, and what it left waiting in
    the outbox is cancelled."""
    return Call("DELETE", path("users", user_id, "connections", app_id), nothing)


def connection(item: dict[str, Any]) -> ConnectedApp:
    return ConnectedApp(
        app_id=str(item["app_id"]),
        name=str(item["name"]),
        hosts=tuple(str(host) for host in item.get("hosts", ())),
        since=maybe_time(item.get("since")),
    )


def token(item: dict[str, Any]) -> Token:
    return Token(
        id=str(item["id"]),
        user_id=str(item["user_id"]),
        name=str(item["name"]),
        state=str(item["state"]),
        created_at=time(item["created_at"]),
        expires_at=maybe_time(item.get("expires_at")),
        last_used_at=maybe_time(item.get("last_used_at")),
        revoked_at=maybe_time(item.get("revoked_at")),
    )
