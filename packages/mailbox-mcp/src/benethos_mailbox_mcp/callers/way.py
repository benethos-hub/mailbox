"""Which tokens a way lets in: an API token in pass-through, the token
of a connection made for this instance's address in the program oauth."""

from __future__ import annotations

from dataclasses import dataclass

from benethos_mailbox_common.values import urls

from ..service import Me
from ..settings import ascii_host


@dataclass(frozen=True, slots=True)
class Way:
    """Which tokens let a caller in. Without ``resource`` the way is
    pass-through: an API token, never the token of a connected app. With
    it the way is oauth: the token of a connection whose addresses hold
    ``resource``, so a token made for another instance in front of the
    same service is not taken here."""

    resource: str | None = None

    @property
    def oauth(self) -> bool:
        return self.resource is not None

    def refuses(self, me: Me | None, api_token: bool) -> str | None:
        """Why the token /v1/me answered ``me`` for is not let in, or
        None. ``api_token`` holds for an API token of the service."""
        connection = me.connection if me is not None else None
        if self.resource is None:
            if connection is None:
                return None
            return "the token of a connected app, in the passthrough program"
        if connection is None:
            if api_token:
                return "an API token, in the oauth program"
            return "the service named no connection for it"
        wanted = _key(self.resource)
        if wanted not in {_key(held) for held in connection.resources}:
            return "the token of a connection made for another address"
        return None


def _key(address: str) -> str:
    """``address`` as it is compared, by the rule the service compares by
    as well, its host as the document of the resource writes it."""
    return urls.as_compared(address, ascii_host)
