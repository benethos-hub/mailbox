"""A new secret of an app tried before it is written: one refresh of one
connected account of the provider, with a client of the app as the
change would make it. The provider tells a refused app from an
account's own trouble, so a mistyped secret is never written. It is no
gate on the provider: when it does not answer, the secret is written
untried, and the answer says so.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from ...config import Settings
from ...data.models import AccountStatus, ProviderType
from ...data.protocols import OAuthClient
from ...errors import (
    AppRefusedError,
    BadRequestError,
    MailboxServiceError,
    ProviderAuthError,
)
from ..accounts import Adapters
from .apps import PROVIDERS, client_id_of

# Whether the provider was asked: it took the secret, or it was not asked.
Tried = Literal["tried", "untried"]

# What an answer says of a new secret, after the change it was part of.
SECRET_SAID: dict[Tried | None, str] = {
    "tried": " The provider took the new secret on a connected account.",
    "untried": (
        " The new secret was not tried: no connected account of the provider"
        " to try it on, a new client id, or the provider did not answer."
    ),
    None: "",
}

# A client of the provider's app as ``Settings`` name it, None where they
# name none or one without a secret. The probe closes it.
Candidate = Callable[[Settings, ProviderType], OAuthClient | None]


class SecretProbe:
    """Tries the secret of an app on one account of its provider that is
    connected and does not wait for a new sign-in. ``candidate`` makes the
    client of the app as a change would make it."""

    def __init__(self, adapters: Adapters, candidate: Candidate) -> None:
        self._adapters = adapters
        self.candidate = candidate

    async def tried(self, step: str, before: Settings, after: Settings) -> Tried:
        """Whether the provider took the secret ``after`` names. Refuses
        with ``400`` a secret the provider refuses, nothing written. Not
        tried for a new client id, which has no account yet, without an
        account, without a secret, or when the provider does not answer."""
        named = client_id_of(step)
        if getattr(before, named) != getattr(after, named):
            return "untried"
        provider = PROVIDERS[step]
        account = self._one(provider)
        if account is None:
            return "untried"
        client = self.candidate(after, provider)
        if client is None:
            return "untried"
        try:
            await self._adapters.refresh_with(account, client)
        except AppRefusedError:
            raise BadRequestError(
                f"{step} refused this secret, nothing was changed: check it "
                "and the app it belongs to"
            ) from None
        except ProviderAuthError:
            # The app was taken. The account has trouble of its own.
            return "tried"
        except MailboxServiceError:
            return "untried"
        finally:
            await client.close()
        return "tried"

    def _one(self, provider: ProviderType) -> str | None:
        """An account of ``provider`` that may refresh, None without one."""
        for account_id in self._adapters.ids():
            if self._adapters.record(account_id).provider is not provider:
                continue
            if self._adapters.status(account_id) is not AccountStatus.NEEDS_REAUTH:
                return account_id
        return None
