"""An account that needs attention carries its fix in its notice: Sign
in again for one the provider no longer accepts, Verify for one that
could not be reached, with a tooltip, and a refusal of Verify in the
provider's words without a prefix of its own."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import AccountStatus
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.errors import ProviderAuthError

from ...conftest import browser_admin
from ...oauth_fake import TokenEndpoint, granted, id_token
from ...ui_helpers import post, sign_in
from .oauth_page_helpers import build, start_sign_in


def _notice(page: str) -> str:
    found = re.search(
        r'<div class="notice (?:err|warn) toolbar"[^>]*>.*?</div>', page, re.S
    )
    assert found, "the page has a notice with its fix"
    return found[0]


@pytest.mark.usefixtures("master_key")
def test_an_account_signed_out_carries_sign_in_again_in_its_notice() -> None:
    client, services = build(
        TokenEndpoint(
            granted("at-1", "rt-1", id_token=id_token(email="me@example.org"))
        )
    )
    sign_in(client, *browser_admin(services))
    location = start_sign_in(client).headers["location"]
    state = re.search(r"state=([^&]+)", location)
    assert state
    client.get("/ui/oauth/microsoft/finish", params={"state": state[1], "code": "c"})
    [account_id] = services.adapters.ids()
    services.repositories.accounts.set_status(account_id, AccountStatus.NEEDS_REAUTH)
    notice = _notice(client.get(f"/ui/accounts/{account_id}").text)
    assert "Microsoft no longer accepts" in notice
    assert 'action="/ui/oauth/microsoft/start"' in notice
    assert "sign in again below" not in notice


def test_an_account_not_reached_carries_verify_in_its_notice(
    ui: TestClient, services: Services, account_id: str
) -> None:
    services.repositories.accounts.set_status(account_id, AccountStatus.UNREACHABLE)
    page = ui.get(f"/ui/accounts/{account_id}").text
    notice = _notice(page)
    assert "could not be reached" in notice
    assert f'action="/ui/accounts/{account_id}/verify"' in notice
    assert re.search(r'<button[^>]*title="Signs in to the provider now', notice)


def test_a_refused_verify_says_the_reason_alone(
    ui: TestClient, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(self: MemoryProvider) -> None:
        raise ProviderAuthError("the server rejected the login")

    monkeypatch.setattr(MemoryProvider, "verify", refuse)
    page = post(ui, f"/ui/accounts/{account_id}/verify").text
    assert "the server rejected the login" in page.lower()
    assert "Not reachable" not in page
