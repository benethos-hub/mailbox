"""A connected account after the OAuth app of its provider changed: the
next use builds its adapter anew with the new app, and what the old one
kept goes with it. An account of another provider keeps its adapter."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols import OAuthClient
from benethos_mailbox_service.errors import ProviderAuthError

from ..conftest import ADMIN
from ..oauth_fake import (
    REDIRECT,
    TokenEndpoint,
    factory,
    granted,
    id_token,
    oauth_client,
    state_of,
)

MS = ProviderType.MICROSOFT

# The vault needs a key to store refresh tokens.
pytestmark = pytest.mark.usefixtures("master_key")


async def _connected(
    endpoint: TokenEndpoint,
) -> tuple[dict[ProviderType, OAuthClient], Services, str]:
    """Services whose app of Microsoft a test swaps, as a change of the
    settings would, and an account signed in with the first app."""
    clients = {MS: oauth_client(endpoint)}
    services = build_services(
        Settings(storage="memory"), provider_factory=factory, oauth_clients=clients
    )
    services.vault.initialize()
    state = state_of(services.oauth.start(ADMIN, MS, REDIRECT))
    account = await services.oauth.finish(ADMIN, MS, state, "c")
    return clients, services, account.id


async def test_the_next_use_refreshes_with_the_new_app() -> None:
    first = TokenEndpoint(
        granted("at-1", "rt-1", id_token=id_token(email="me@example.org")),
        granted("at-2", "rt-2"),
    )
    clients, services, account_id = await _connected(first)
    await services.accounts.verify(ADMIN, account_id)
    assert len(first.forms) == 2
    second = TokenEndpoint(granted("at-3", "rt-3"))
    clients[MS] = oauth_client(second)
    await services.accounts.verify(ADMIN, account_id)
    assert len(first.forms) == 2
    assert second.forms[0]["grant_type"] == "refresh_token"
    assert second.forms[0]["refresh_token"] == "rt-2"


async def test_a_refusal_kept_from_the_old_app_is_gone() -> None:
    first = TokenEndpoint(
        granted("at-1", "rt-1", id_token=id_token(email="me@example.org")),
        (400, {"error": "invalid_grant"}),
    )
    clients, services, account_id = await _connected(first)
    verify = services.accounts.verify
    with pytest.raises(ProviderAuthError):
        await verify(ADMIN, account_id)
    # The old app's refusal is kept: no second request to it.
    with pytest.raises(ProviderAuthError):
        await verify(ADMIN, account_id)
    assert len(first.forms) == 2
    second = TokenEndpoint(granted("at-2", "rt-2"))
    clients[MS] = oauth_client(second)
    await verify(ADMIN, account_id)
    assert len(second.forms) == 1


async def test_an_account_of_another_provider_keeps_its_adapter() -> None:
    first = TokenEndpoint(
        granted("at-1", "rt-1", id_token=id_token(email="me@example.org"))
    )
    clients, services, account_id = await _connected(first)
    other = (
        await services.accounts.create(ADMIN, ProviderType.MEMORY, "other@example.org")
    ).id
    adapters = services.adapters
    kept, signed_in = adapters.get(other), adapters.get(account_id)
    clients[MS] = oauth_client(TokenEndpoint())
    assert adapters.get(other) is kept
    assert adapters.get(account_id) is not signed_in
