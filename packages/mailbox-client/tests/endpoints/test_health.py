"""Whether the service answers, the same for both clients."""

from __future__ import annotations

from collections.abc import Callable

from benethos_mailbox_client import Health, ServiceHealth

from .api_fake import FakeApi


async def test_health(make_client: Callable) -> None:
    api = FakeApi({"status": "ok", "version": "0.3.1"})
    assert await make_client(api).health() == Health("ok", "0.3.1")
    assert api.call() == ("GET", "/health", {}, None)


async def test_get_health_names_the_version(make_client: Callable) -> None:
    api = FakeApi({"status": "ok", "version": "0.16.0"})
    assert await make_client(api).get_health() == ServiceHealth("ok", "0.16.0")
    assert api.call() == ("GET", "/v1/health", {}, None)
