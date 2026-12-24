"""The pages name an account by its address to whoever may act on it, also
without the right to list accounts, and no other account."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, ProviderType

from ...conftest import ADMIN, browser_user, create_account
from ...ui_helpers import sign_in

OTHER = "other@example.org"


def _signed_in(
    client: TestClient, services: Services, account_id: str, allow: str, *service: str
) -> str:
    """Signed in with one right on one of two accounts. The id of the
    user."""
    create_account(services.accounts, ProviderType.MEMORY, OTHER)
    grant = Grant(accounts=[account_id], allow=[allow])
    name, password = browser_user(services, grant, service=list(service))
    sign_in(client, name, password)
    [user] = [u for u in services.users.list_users(ADMIN) if u.name == name]
    return user.id


@pytest.mark.parametrize(
    ("rights", "path", "field"),
    [
        (["mail.read"], "/ui/mail", 'type="checkbox" name="account"'),
        (["audit"], "/ui/sends", "<option"),
        (
            ["mail.read", "webhooks.manage"],
            "/ui/webhooks/new",
            'type="checkbox" name="accounts"',
        ),
    ],
    ids=["mail search", "sends", "webhook"],
)
def test_a_filter_offers_the_account_by_its_address(
    app_client: TestClient,
    services: Services,
    account_id: str,
    rights: list[str],
    path: str,
    field: str,
) -> None:
    _signed_in(app_client, services, account_id, *rights)
    page = app_client.get(path)
    assert page.status_code == 200
    choice = rf'{field}[^>]*value="{account_id}"[^>]*>\s*me@example.com'
    assert re.search(choice, page.text), page.text
    assert OTHER not in page.text
    assert not re.search(r">\s*acc_", page.text)


def test_the_own_page_names_the_account_in_its_grants(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    user_id = _signed_in(app_client, services, account_id, "mail.read")
    page = app_client.get(f"/ui/users/{user_id}?tab=rights")
    assert page.status_code == 200
    assert '<span class="tag">me@example.com</span>' in page.text
    assert OTHER not in page.text and not re.search(r">\s*acc_", page.text)
