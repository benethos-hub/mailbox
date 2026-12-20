"""An account removed leaves the account lists of webhooks. A list left
empty stays empty, never None, which would be every account."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import ProviderType

from ...conftest import ADMIN, create_account
from ..conftest import Receiver
from ..webhook_helpers import hook, mark_read

pytestmark = pytest.mark.usefixtures("master_key")


def _other(services: Services) -> str:
    return create_account(services.accounts, ProviderType.MEMORY, "b@example.com").id


def _webhook(client: TestClient, webhook_id: str) -> dict[str, object]:
    answer = client.get(f"/v1/webhooks/{webhook_id}")
    assert answer.status_code == 200, answer.text
    shown: dict[str, object] = answer.json()
    return shown


def test_a_webhook_on_two_accounts_keeps_the_other(
    client: TestClient, ready: Services, account_id: str
) -> None:
    gone = _other(ready)
    made = hook(client, accounts=[gone, account_id])
    assert client.delete(f"/v1/accounts/{gone}").status_code == 204
    assert _webhook(client, made["id"])["accounts"] == [account_id]


async def test_a_webhook_on_the_removed_account_alone_hears_nothing(
    client: TestClient, services: Services, account_id: str, receiver: Receiver
) -> None:
    gone = (
        await services.accounts.create(ADMIN, ProviderType.MEMORY, "b@example.com")
    ).id
    made = hook(client, accounts=[gone])
    assert client.delete(f"/v1/accounts/{gone}").status_code == 204
    assert _webhook(client, made["id"])["accounts"] == []

    mark_read(client, account_id, "m0")
    await services.deliveries.deliver_due()
    assert receiver.posts == []


def test_a_webhook_on_every_account_stays_so(
    client: TestClient, ready: Services
) -> None:
    gone = _other(ready)
    made = hook(client)
    assert client.delete(f"/v1/accounts/{gone}").status_code == 204
    assert _webhook(client, made["id"])["accounts"] is None


def test_the_audit_holds_the_change_of_the_webhook(
    client: TestClient, ready: Services, account_id: str
) -> None:
    gone = _other(ready)
    made = hook(client, accounts=[gone, account_id])
    hook(client, accounts=[account_id])
    assert client.delete(f"/v1/accounts/{gone}").status_code == 204
    newest = ready.audit.list_activity(ADMIN, limit=2).items
    assert sorted(r.activity for r in newest) == [
        "accounts.removed",
        "webhooks.changed",
    ]
    [changed] = [r for r in newest if r.activity == "webhooks.changed"]
    assert changed.record == made["id"]
