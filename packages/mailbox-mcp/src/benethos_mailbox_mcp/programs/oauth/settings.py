"""The settings of the oauth program: each caller comes with the token
an authorization server gave it for this server's public address."""

from __future__ import annotations

from pydantic import field_validator

from ...settings import public
from ..passthrough import PassthroughSettings


class OAuthSettings(PassthroughSettings):
    """The settings of pass-through, and the two addresses: the one
    clients reach this server at, with its path, e.g.
    https://mcp.example.org/mcp, and the public address of the
    authorization server, e.g. https://auth.example.org. Both are
    needed."""

    public_url: str
    authorization_server: str

    @field_validator("public_url", "authorization_server")
    @classmethod
    def _public(cls, value: str) -> str:
        """An address clients reach: https, http only for this machine,
        no user, query or fragment."""
        public(value)
        return value
