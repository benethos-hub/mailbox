"""A new secret of an app is tried before it is written: one refresh of
one connected account of the provider, through the account's own path,
so a refresh token the provider rotates is stored. A secret the provider
refuses is not written. An account with trouble of its own, a provider
that does not answer, a new client id or no account to try it on write
the secret, and the answer says whether it was tried."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import (
    Services,
    build_services,
    create_app,
    providers,
)
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Account, AccountStatus, ProviderType
from benethos_mailbox_service.data.protocols import OAuthClient
from benethos_mailbox_service.data.protocols.http import ApiClient

from ...conftest import CHEAP, browser_admin
from ...oauth_fake import TokenEndpoint, granted
from ...ui_helpers import post, sign_in

# What stands in for client secrets here, never on the page.
HIDDEN = "the-secret-set-now"
NEW_ONE = "a-new-one-to-try"
ACCOUNT = "acc_gmail"

# The vault needs a key to seal.
pytestmark = pytest.mark.usefixtures("master_key")


class _Probed:
    """The service, its admin signed in, and the token endpoint the
    candidate client asks."""

    def __init__(
        self, client: TestClient, services: Services, password: str, endpoint: Any
    ) -> None:
        self.client = client
        self.services = services
        self.password = password
        self.endpoint: TokenEndpoint = endpoint

    def change(self, **form: str) -> str:
        """The dialog of the Google client sent with the password."""
        fields = {"client_id": "client.example.org", **form}
        sent = post(
            self.client,
            "/ui/settings/app/google",
            {**fields, "password": self.password},
        )
        return sent.text

    def secret(self) -> str | None:
        value = self.services.settings.live.current().oauth_google_client_secret
        return None if value is None else value.get_secret_value()

    def status(self) -> AccountStatus:
        return self.services.repositories.accounts.get(ACCOUNT).status

    def refresh_token(self) -> str:
        return self.services.vault.read(ACCOUNT, "refresh_token").get_secret_value()


@pytest.fixture
def probed(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Probed]:
    """A Google client taken into the database, a Gmail account with its
    refresh token, and the candidate client asking a fake endpoint."""
    endpoint = TokenEndpoint()

    def candidate(settings: Settings, provider: ProviderType) -> OAuthClient | None:
        app = providers.oauth_apps(settings).get(provider)
        if app is None or app.client_secret is None:
            return None
        return OAuthClient(app, ApiClient(transport=httpx.MockTransport(endpoint)))

    monkeypatch.setattr(providers, "candidate_client", candidate)
    settings = Settings(
        storage="memory",
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(HIDDEN),
    )
    services = build_services(settings, password_hasher=CHEAP)
    services.vault.initialize()
    services.settings.live.take_once()
    services.repositories.accounts.add(
        Account(id=ACCOUNT, provider=ProviderType.GMAIL, email="a@example.org")
    )
    services.vault.store(ACCOUNT, "refresh_token", SecretStr("rt-0"))
    with TestClient(create_app(settings, services)) as client:
        name, password = browser_admin(services)
        sign_in(client, name, password)
        yield _Probed(client, services, password, endpoint)


@pytest.mark.parametrize("error", ["invalid_client", "unauthorized_client"])
def test_a_secret_the_provider_refuses_is_not_written(
    probed: _Probed, error: str
) -> None:
    probed.endpoint.replies = [(400, {"error": error})]
    answer = probed.change(secret=NEW_ONE)
    assert "google refused this secret, nothing was changed" in answer
    assert probed.secret() == HIDDEN
    # The refresh asked with the new secret, for the account's token.
    (form,) = probed.endpoint.forms
    assert form["client_secret"] == NEW_ONE
    assert form["refresh_token"] == "rt-0"
    assert probed.status() is AccountStatus.CONNECTED
    assert NEW_ONE not in answer and HIDDEN not in answer


def test_a_secret_the_provider_takes_is_written_and_a_rotation_is_kept(
    probed: _Probed,
) -> None:
    probed.endpoint.replies = [granted(refresh="rt-1")]
    answer = probed.change(secret=NEW_ONE)
    assert "The provider took the new secret on a connected account." in answer
    assert probed.secret() == NEW_ONE
    assert probed.refresh_token() == "rt-1"


def test_an_account_with_trouble_of_its_own_keeps_its_status(
    probed: _Probed,
) -> None:
    probed.endpoint.replies = [(400, {"error": "invalid_grant"})]
    answer = probed.change(secret=NEW_ONE)
    assert "The provider took the new secret" in answer
    assert probed.secret() == NEW_ONE
    assert probed.status() is AccountStatus.CONNECTED


def test_a_provider_that_does_not_answer_is_no_gate(probed: _Probed) -> None:
    probed.endpoint.replies = [(503, {"error": "temporarily_unavailable"})]
    answer = probed.change(secret=NEW_ONE)
    assert "The new secret was not tried" in answer
    assert probed.secret() == NEW_ONE
    assert probed.status() is AccountStatus.CONNECTED


def test_an_account_that_waits_for_a_sign_in_is_not_asked(probed: _Probed) -> None:
    probed.services.repositories.accounts.set_status(
        ACCOUNT, AccountStatus.NEEDS_REAUTH
    )
    answer = probed.change(secret=NEW_ONE)
    assert "The new secret was not tried" in answer
    assert probed.endpoint.forms == []
    assert probed.secret() == NEW_ONE


def test_a_new_client_id_is_not_tried(probed: _Probed) -> None:
    answer = probed.change(client_id="other.example.org", secret=NEW_ONE)
    assert "The new secret was not tried" in answer
    assert probed.endpoint.forms == []
    assert probed.services.settings.live.current().oauth_google_client_id == (
        "other.example.org"
    )


def test_a_change_without_a_secret_asks_nothing(probed: _Probed) -> None:
    answer = probed.change()
    assert "App changed." in answer and "secret was not tried" not in answer
    assert probed.endpoint.forms == []
    assert probed.secret() == HIDDEN
