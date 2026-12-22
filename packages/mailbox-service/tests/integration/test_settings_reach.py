"""The settings a part takes through a callable of the assembly reach it
at its next use, each under its own name: the pace towards an IMAP server
and the timeout of a webhook."""

from __future__ import annotations

from typing import Any, cast

import pytest

from benethos_mailbox_service.assembly import providers
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols import WebhookPoster
from benethos_mailbox_service.data.protocols.http import SafeFetcher
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.settings import LiveSettings


@pytest.fixture
def live() -> LiveSettings:
    built = LiveSettings(
        Settings(storage="memory"), InMemorySettingsRepository(), ActivityLog()
    )
    built.take_once()
    return built


def test_each_number_of_the_pace_reaches_the_adapter(
    live: LiveSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    handed: dict[str, Any] = {}

    def build(kind: ProviderType, *_: Any, **how: Any) -> None:
        handed.update(how)

    class Fetcher:
        connect_address = None

    monkeypatch.setattr(providers, "build_provider", build)
    make: Any = providers.provider_factory(
        live.start, cast(SafeFetcher, Fetcher()), live
    )
    make(ProviderType.IMAP)
    # Numbers no two of which are alike, so none can stand for another.
    changed = {
        "imap_requests_per_minute": 11,
        "imap_burst": 12,
        "imap_attempts": 13,
        "imap_first_pause": 14,
        "imap_longest_pause": 15,
    }
    live.save(dict(changed), (), HOST)
    pace = handed["pace"]()
    assert (
        pace.per_minute,
        pace.burst,
        pace.attempts,
        pace.first_pause,
        pace.longest_pause,
    ) == (11, 12, 13, 14, 15)


async def test_the_timeout_of_a_webhook_is_read_at_each_post(
    live: LiveSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited: list[float] = []

    async def posted(self: WebhookPoster, *given: Any) -> int:
        waited.append(given[-1])
        return 204

    monkeypatch.setattr(WebhookPoster, "_posted", posted)
    poster = providers.poster(live.start, None, live)
    await poster.post("https://hooks.example.org/", b"{}", {})
    live.set("webhook_timeout", 3, HOST)
    await poster.post("https://hooks.example.org/", b"{}", {})
    assert waited == [10, 3]
