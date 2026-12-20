"""After the OAuth app of a provider changed: a connected account's next
use builds its adapter anew with the new app, and what the old one kept
goes with it. A run still on the old app keeps the old adapter, so two
states in turn build nothing anew. An account of another provider keeps its adapter. A
sign-in started with the old app ends with a plain word."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols import App, OAuthClient
from benethos_mailbox_service.data.protocols.http import ApiClient
from benethos_mailbox_service.data.providers.microsoft import (
    endpoints as microsoft_endpoints,
)
from benethos_mailbox_service.domain.accounts.signin import APP_CHANGED, UNKNOWN
from benethos_mailbox_service.errors import BadRequestError, ProviderAuthError

from ..clocks import Clock
from ..conftest import ADMIN
from ..oauth_fake import (
    NOW,
    PENDING,
    REDIRECT,
    TokenEndpoint,
    code,
    factory,
    granted,
    id_token,
    oauth_client,
    signed_in,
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


async def test_two_states_in_turn_keep_one_adapter_each() -> None:
    first = TokenEndpoint(
        granted("at-1", "rt-1", id_token=id_token(email="me@example.org")),
        granted("at-2", "rt-2"),
    )
    clients, services, account_id = await _connected(first)
    before = clients[MS]
    after = oauth_client(second := TokenEndpoint(granted("at-3", "rt-3")))
    adapters, verify = services.adapters, services.accounts.verify
    await verify(ADMIN, account_id)
    old = adapters.get(account_id)
    clients[MS] = after
    await verify(ADMIN, account_id)
    new = adapters.get(account_id)
    # A round on the state before the change and a request on the state
    # after it, in turn: each keeps its adapter and its access token.
    for _ in range(20):
        clients[MS] = before
        assert adapters.get(account_id) is old
        await verify(ADMIN, account_id)
        clients[MS] = after
        assert adapters.get(account_id) is new
        await verify(ADMIN, account_id)
    assert (len(first.forms), len(second.forms)) == (2, 1)


# --- a sign-in open while the app changes ---------------------------------------------


def _app(endpoint: TokenEndpoint, client_id: str, value: str) -> OAuthClient:
    app = App(microsoft_endpoints(), client_id, SecretStr(value))
    return OAuthClient(app, ApiClient(transport=httpx.MockTransport(endpoint)))


def _services(
    clients: dict[ProviderType, OAuthClient], clock: Clock | None = None
) -> Services:
    services = build_services(
        Settings(storage="memory"),
        provider_factory=factory,
        oauth_clients=clients,
        **({"clock": clock} if clock is not None else {}),
    )
    services.vault.initialize()
    return services


async def test_a_sign_in_in_the_browser_ends_when_its_app_changed() -> None:
    endpoint = TokenEndpoint(signed_in())
    clients = {MS: _app(endpoint, "client-1", "first")}
    services = _services(clients)
    state = state_of(services.oauth.start(ADMIN, MS, REDIRECT))
    clients[MS] = _app(endpoint, "client-2", "second")
    with pytest.raises(BadRequestError, match=APP_CHANGED):
        await services.oauth.finish(ADMIN, MS, state, "c")
    assert endpoint.forms == []
    # It is gone: the same state is unknown now.
    with pytest.raises(BadRequestError, match=UNKNOWN):
        await services.oauth.finish(ADMIN, MS, state, "c")


async def test_a_new_secret_for_the_same_app_ends_no_sign_in() -> None:
    endpoint = TokenEndpoint(signed_in())
    clients = {MS: _app(endpoint, "client-1", "first")}
    services = _services(clients)
    state = state_of(services.oauth.start(ADMIN, MS, REDIRECT))
    clients[MS] = _app(endpoint, "client-1", "second")
    account = await services.oauth.finish(ADMIN, MS, state, "c")
    assert account.email == "me@example.org"
    assert endpoint.forms[0]["client_secret"] == "second"


async def test_a_sign_in_with_a_code_ends_when_its_app_changed() -> None:
    clock = Clock(NOW)
    endpoint = TokenEndpoint(code(), PENDING, signed_in())
    clients = {MS: _app(endpoint, "client-1", "first")}
    services = _services(clients, clock)
    started = await services.oauth.start_device(ADMIN, MS)
    clients[MS] = _app(endpoint, "client-2", "second")
    clock.now += timedelta(seconds=5)
    with pytest.raises(BadRequestError, match=APP_CHANGED):
        await services.oauth.poll_device(ADMIN, MS, started.id)
    assert len(endpoint.forms) == 1
    with pytest.raises(BadRequestError, match=UNKNOWN):
        await services.oauth.poll_device(ADMIN, MS, started.id)
