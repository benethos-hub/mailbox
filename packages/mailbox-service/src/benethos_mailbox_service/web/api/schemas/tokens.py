"""API tokens: made, listed, never with their secret but once. The apps
a user connected."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from ....data.models import ApiToken, AppConnection
from ....domain.connect import app_hosts


class TokenCreate(BaseModel):
    name: str
    expires_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "With a time zone, e.g. 2026-12-31T23:59:59Z. At most 3650 days, "
            "ten years, ahead. Null: the token has no end."
        ),
    )


class TokenInfo(BaseModel):
    """A token without its secret."""

    id: str
    user_id: str
    name: str
    state: Literal["active", "expired", "revoked"] = Field(
        description="Whether the token authenticates now"
    )
    created_at: datetime
    expires_at: datetime | None = None
    last_used_at: datetime | None = Field(
        default=None,
        description=(
            "The last call with the token, noted at most every 30 seconds, "
            "null for none yet"
        ),
    )
    revoked_at: datetime | None = None

    @classmethod
    def of(cls, token: ApiToken, state: str) -> TokenInfo:
        return cls.model_validate(
            {**token.model_dump(exclude={"token_hash"}), "state": state}
        )


class TokenCreated(TokenInfo):
    token: str = Field(description="The token itself. Shown this once only.")


class ConnectionInfo(BaseModel):
    """An app the user allowed to work as it, through an authorization
    server. Ending it refuses the app's tokens at once."""

    app_id: str
    name: str = Field(description="The name the app gave itself")
    hosts: list[str] = Field(description="Where its sign-in goes back to")
    since: datetime | None = Field(
        default=None, description="When the user allowed it, if the server says"
    )

    @classmethod
    def of(cls, connection: AppConnection) -> ConnectionInfo:
        app = connection.app
        return cls(
            app_id=app.id,
            name=app.name,
            hosts=app_hosts(app.redirects),
            since=connection.since,
        )
