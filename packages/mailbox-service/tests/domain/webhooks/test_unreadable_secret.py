"""A webhook whose signing secret the service cannot open."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services

from ...clocks import Clock
from ..conftest import Receiver
from ..webhook_helpers import hook, mark_read

pytestmark = pytest.mark.usefixtures("master_key")


async def test_a_secret_that_does_not_open_is_a_try_that_failed(
    client: TestClient,
    services: Services,
    account_id: str,
    receiver: Receiver,
    delivery_clock: Clock,
) -> None:
    """A damaged row, or a database beside another key: the owner sees it
    and can make a new secret."""
    created = hook(client)
    services.repositories.webhooks.set_secret(
        created["id"], services.vault.seal("another", SecretStr("x"))
    )
    mark_read(client, account_id, "m0")
    await services.deliveries.deliver_due()
    failed = services.repositories.webhooks.get(created["id"])
    assert failed.webhook.last_error is not None
    assert (failed.delivery.attempts, receiver.posts) == (1, [])
    assert failed.delivery.next_attempt_at > delivery_clock.now
    shown = client.get(f"/v1/webhooks/{created['id']}").json()
    assert len(shown["deliveries"]) == 1
    # Not tried again before it is due.
    await services.deliveries.deliver_due()
    assert services.repositories.webhooks.get(created["id"]).delivery.attempts == 1

    renewed = client.post(f"/v1/webhooks/{created['id']}/secret")
    assert renewed.status_code == 200
    delivery_clock.now += timedelta(hours=1)
    await services.deliveries.deliver_due()
    assert len(receiver.posts) == 1
    assert services.repositories.webhooks.get(created["id"]).webhook.last_error is None
