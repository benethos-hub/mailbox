"""What the tests of the OAuth pages share: the app built around a fake
token endpoint, and a sign-in at the provider started as a browser
starts it."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols.http import ApiClient
from benethos_mailbox_service.data.protocols.oauth import App, OAuthClient
from benethos_mailbox_service.data.providers.microsoft import (
    endpoints as microsoft_endpoints,
)

from ...clocks import Clock
from ...conftest import CHEAP
from ...oauth_fake import TokenEndpoint, factory
from ...ui_helpers import post


def build(
    endpoint: TokenEndpoint,
    clock: Clock | None = None,
    app: App | None = None,
    **settings: Any,
) -> tuple[TestClient, Services]:
    config = Settings(storage="memory", **settings)
    app = app or App(microsoft_endpoints(), "client-1", SecretStr("app-secret"))
    client = OAuthClient(app, ApiClient(transport=httpx.MockTransport(endpoint)))
    services = build_services(
        config,
        provider_factory=factory,
        oauth_clients={ProviderType.MICROSOFT: client},
        password_hasher=CHEAP,
        **({"clock": clock} if clock is not None else {}),
    )
    services.vault.initialize()
    # Where the service is opened: its cookies go over https alone there.
    at = config.public_url or "http://testserver"
    return TestClient(create_app(config, services), base_url=at), services


def start_sign_in(client: TestClient, **fields: str) -> httpx.Response:
    """A sign-in at Microsoft started from a page, not followed."""
    answer = post(client, "/ui/oauth/microsoft/start", fields, follow_redirects=False)
    assert answer.status_code == 303, answer.text
    return answer
