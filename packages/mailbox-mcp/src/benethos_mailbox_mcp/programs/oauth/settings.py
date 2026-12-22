"""The settings of the oauth program: each caller comes with the token
an authorization server gave it for this server's public address."""

from __future__ import annotations

from pydantic import Field, ValidationInfo, field_validator

from ...settings import public
from ..passthrough import PassthroughSettings


class OAuthSettings(PassthroughSettings):
    """The settings of pass-through, and the two addresses: the one
    clients reach this server at, with its path, e.g.
    https://mcp.example.org/mcp, and the public address of the
    authorization server, e.g. https://auth.example.org. Both are
    needed, but in a catalogue, which heeds neither."""

    public_url: str | None = Field(default=None, validate_default=True)
    authorization_server: str | None = Field(default=None, validate_default=True)

    @field_validator("public_url", "authorization_server")
    @classmethod
    def _public(cls, value: str | None, info: ValidationInfo) -> str | None:
        """An address clients reach: https, http only for this machine,
        no user, query or fragment, its host in ASCII. Needed, but in a
        catalogue."""
        if info.data.get("catalogue"):
            return value
        if value is None:
            raise ValueError("needed outside a catalogue")
        return public(value)
