"""The attempts, pauses and timeout of a webhook post while the service
runs (docs/mailbox-service/concept/settings.md): the attempts and the
pause are read at each failure, a retry planned already keeps its time,
a post reads its timeout when it starts."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.protocols.http import WebhookPoster
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.errors import (
    OutcomeUnknownError,
    ProviderUnavailableError,
)

from ...clocks import Clock
from ..conftest import Receiver
from ..webhook_helpers import hook, mark_read

pytestmark = pytest.mark.usefixtures("master_key")


def stored(services: Services, webhook_id: str) -> Any:
    return services.repositories.webhooks.get(webhook_id)


async def test_changed_attempts_and_pauses_apply_from_the_next_failure(
    client: TestClient,
    services: Services,
    account_id: str,
    receiver: Receiver,
    delivery_clock: Clock,
) -> None:
    created = hook(client)
    mark_read(client, account_id, "m0")
    receiver.failure = ProviderUnavailableError("hooks.example.com is not reachable")
    await services.deliveries.deliver_due()
    planned = stored(services, created["id"]).delivery.next_attempt_at
    assert planned == delivery_clock.now + timedelta(seconds=30)
    live = services.settings.live
    live.set("webhook_first_retry", 5, HOST)
    live.set("webhook_attempts", 3, HOST)
    # The retry planned keeps its time.
    assert stored(services, created["id"]).delivery.next_attempt_at == planned
    delivery_clock.now = planned
    await services.deliveries.deliver_due()
    record = stored(services, created["id"])
    # The pause after this failure is the new one, doubled once.
    assert record.delivery.next_attempt_at == delivery_clock.now + timedelta(seconds=10)
    delivery_clock.now = record.delivery.next_attempt_at
    await services.deliveries.deliver_due()
    record = stored(services, created["id"])
    assert record.delivery.attempts == 0
    assert record.webhook.last_error.endswith("dropped after 3 attempts")


async def test_a_post_reads_its_timeout_when_it_starts() -> None:
    seconds = [5.0]
    seen: list[float] = []

    async def resolve(host: str, port: int) -> list[str]:
        return ["192.168.1.10"]

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(204)

    poster = WebhookPoster(
        resolve=resolve,
        transport=httpx.MockTransport(answer),
        timeout=lambda: seconds[0],
    )
    await poster.post("http://n8n.home:5678/webhook/mail", b"{}", {})
    seconds[0] = 1.0
    await poster.post("http://n8n.home:5678/webhook/mail", b"{}", {})
    assert seen == [5.0, 1.0]


async def test_a_receiver_that_answers_drop_by_drop_meets_the_timeout() -> None:
    """The timeout holds for the whole post, not for each read: one slow
    receiver held up the webhooks of every user."""

    async def answer(request: httpx.Request) -> httpx.Response:
        for _ in range(100):
            await anyio.sleep(0.05)
        return httpx.Response(200)

    async def resolve(host: str, port: int) -> list[str]:
        return ["192.168.1.10"]

    poster = WebhookPoster(
        resolve=resolve, transport=httpx.MockTransport(answer), timeout=0.1
    )
    with anyio.fail_after(2), pytest.raises(OutcomeUnknownError, match="in time"):
        await poster.post("http://hooks.example/x", b"{}", {})
