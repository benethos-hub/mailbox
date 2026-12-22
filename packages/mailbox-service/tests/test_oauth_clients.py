"""The OAuth clients of the assembly follow the settings of the run in
progress: a provider whose app changed gets a new client, one whose app
was removed none, the others keep theirs. There is one client to an app,
however often two states ask in turn."""

from __future__ import annotations

from pathlib import Path

import anyio
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.assembly import build_services, providers
from benethos_mailbox_service.assembly.providers import OAuthClients
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols import App, OAuthClient
from benethos_mailbox_service.data.protocols.http import ApiClient

GMAIL, MICROSOFT = ProviderType.GMAIL, ProviderType.MICROSOFT


def _google(client_id: str, value: str) -> Settings:
    return Settings(
        storage="memory",
        oauth_google_client_id=client_id,
        oauth_google_client_secret=SecretStr(value),
    )


class _State:
    """A state of the settings, changed by the test as a change would."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def __call__(self) -> Settings:
        return self.settings


def test_the_same_state_answers_the_same_client() -> None:
    clients = OAuthClients(_State(_google("one", "first")))
    assert clients[GMAIL] is clients[GMAIL]
    assert set(clients) == {GMAIL, MICROSOFT}


def test_a_new_app_of_a_provider_gets_a_new_client_and_the_other_keeps_its() -> None:
    state = _State(_google("one", "first"))
    clients = OAuthClients(state)
    google, microsoft = clients[GMAIL], clients[MICROSOFT]
    state.settings = _google("one", "second")
    assert clients[GMAIL] is not google
    assert clients[GMAIL].app.client_id == "one"
    assert clients[MICROSOFT] is microsoft
    # A state read anew with the same values keeps the clients.
    state.settings = _google("one", "second")
    assert clients[MICROSOFT] is microsoft


def test_a_removed_app_is_no_longer_offered() -> None:
    state = _State(_google("one", "first"))
    clients = OAuthClients(state)
    assert GMAIL in clients
    state.settings = Settings(storage="memory")
    assert GMAIL not in clients
    assert clients.get(GMAIL) is None
    assert set(clients) == {MICROSOFT}


def test_a_client_given_up_is_closed_with_the_others() -> None:
    state = _State(_google("one", "first"))
    clients = OAuthClients(state)
    google = clients[GMAIL]
    closed: list[object] = []

    async def close() -> None:
        closed.append(google)

    google.close = close  # type: ignore[method-assign]
    state.settings = _google("two", "second")
    assert clients[GMAIL] is not google
    # Still open: an account's adapter may be in a request with it.
    assert closed == []
    anyio.run(clients.close)
    assert closed == [google]


def test_the_services_offer_what_the_clients_hold_now() -> None:
    state = _State(_google("one", "first"))
    clients = OAuthClients(state)
    services = build_services(Settings(storage="memory"), oauth_clients=clients)
    assert GMAIL in services.oauth.providers()
    assert services.adapters.signs_in_with_oauth(GMAIL)
    state.settings = Settings(storage="memory")
    assert GMAIL not in services.oauth.providers()
    assert not services.adapters.signs_in_with_oauth(GMAIL)


def test_two_states_in_turn_keep_one_client_each(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[OAuthClient] = []

    class Counted(OAuthClient):
        def __init__(self, app: App, http: ApiClient) -> None:
            super().__init__(app, http)
            built.append(self)

    monkeypatch.setattr(providers, "OAuthClient", Counted)
    # A round still on the state before a change and a request on the
    # state after it ask in turn.
    first = Settings(storage="memory", oauth_microsoft_tenant="common")
    second = Settings(storage="memory", oauth_microsoft_tenant="organizations")
    state = _State(first)
    clients = OAuthClients(state)
    before = clients[MICROSOFT]
    state.settings = second
    after = clients[MICROSOFT]
    for _ in range(100):
        state.settings = first
        assert clients[MICROSOFT] is before
        state.settings = second
        assert clients[MICROSOFT] is after
    # A state read anew with the values of one before takes its client.
    state.settings = Settings(storage="memory", oauth_microsoft_tenant="common")
    assert clients[MICROSOFT] is before
    assert built == [before, after]


def test_an_app_that_cannot_be_built_fails_for_its_own_accounts_alone(
    tmp_path: Path,
) -> None:
    state = _State(_google("one", "first"))
    clients = OAuthClients(state)
    state.settings = Settings(
        storage="memory",
        oauth_google_client_id="one",
        oauth_google_client_secret_file=tmp_path / "gone",
    )
    assert set(clients) == {MICROSOFT}
    assert clients[MICROSOFT].app.client_id
    with pytest.raises(OSError, match="gone"):
        clients[GMAIL]
