"""A secret the service holds never shows in its log or an error text."""

from __future__ import annotations

import json
import logging
import logging.config
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_common.log import redact
from benethos_mailbox_service import logs
from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols.http import ApiClient
from benethos_mailbox_service.data.protocols.oauth import App, OAuthClient
from benethos_mailbox_service.data.providers import sign_in
from benethos_mailbox_service.errors import ProviderError
from benethos_mailbox_service.web.api.errors import api_error
from benethos_mailbox_service.web.pages.forms import FormFailedError, failing

from ..conftest import forget_secrets

MASKED = "hunter2-but-longer"


def test_the_log_masks_message_arguments_and_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logging.config.dictConfig(logs.log_config("info", colours=False))
    redact.note(MASKED)
    log = logging.getLogger(f"{logs.PACKAGE}.data.providers")
    log.warning("login with %s refused", MASKED)
    try:
        raise RuntimeError(f"the server echoed {MASKED}")
    except RuntimeError:
        log.exception("a library failed")
    err = capsys.readouterr().err
    assert MASKED not in err
    assert "login with *** refused" in err
    assert "RuntimeError: the server echoed ***" in err


async def test_the_vault_notes_what_it_decrypts(
    master_key: None, services: Services
) -> None:
    services.vault.initialize()
    services.vault.store("acc_1", "password", SecretStr(MASKED))
    forget_secrets()
    assert services.vault.read("acc_1", "password").get_secret_value() == MASKED
    assert redact.redact(MASKED) == "***"


async def test_tokens_from_a_provider_are_noted() -> None:
    access = "access-token-from-the-provider"
    refresh = "refresh-token-from-the-provider"

    def endpoint(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"access_token": access, "refresh_token": refresh, "expires_in": 3600},
        )

    app = App(sign_in(ProviderType.MICROSOFT, "common"), "client", None)
    client = OAuthClient(
        app,
        ApiClient(transport=httpx.MockTransport(endpoint)),
        lambda: datetime(2026, 9, 28, tzinfo=UTC),
    )
    await client.refresh(SecretStr("an-old-refresh-token"))
    assert redact.redact(f"{access} {refresh}") == "*** ***"


def _refused_on_a_page(error: Exception) -> None:
    """``error`` raised in a form of the UI."""
    with failing("/ui/accounts"):
        raise error


def test_an_error_text_is_masked_in_the_api_and_the_ui() -> None:
    redact.note(MASKED)
    error = ProviderError(f"the server said: bad password {MASKED}")
    body = json.loads(api_error(error).body)
    assert body["error"]["message"] == "the server said: bad password ***"
    refused = pytest.raises(FormFailedError, _refused_on_a_page, error)
    assert refused.value.error == "The server said: bad password ***."
