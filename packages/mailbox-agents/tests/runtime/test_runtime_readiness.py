"""Whether an agent can start: the accounts it works on, the settings it
misses, and what its preparation found."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.readiness import (
    accounts_of,
    readiness,
    start,
)

from ..agents_fake import ACCOUNT, wire_message
from ..agents_helpers import Echo, Wired, settings, wired

REF = MessageRef(account_id=ACCOUNT, message_id="m1")


@pytest.fixture
async def readiness_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with wired(tmp_path) as found:
        found.service.add(wire_message("m1"), change=None)
        yield found


async def test_the_accounts_are_those_named_or_else_those_granted(
    readiness_world: Wired,
) -> None:
    assert await accounts_of(settings(accounts=["named"]), readiness_world.mailbox) == [
        "named"
    ]
    assert await accounts_of(settings(), readiness_world.mailbox) == [ACCOUNT]


class Configured(Echo):
    """Asks a model or not, as its configuration says once prepared."""

    asks = False
    prepared = False

    def prepare(self) -> None:
        self.prepared = True

    def asks_model(self) -> bool:
        assert self.prepared, "asked before it was prepared"
        return self.asks


MAILBOX = {"service_url": "https://mailbox.example.test", "service_token": "t"}
# The model alias the helper sets: the gateway's URL and key are missing.
GATEWAY = ("MAILBOX_AGENTS_GATEWAY_URL", "MAILBOX_AGENTS_GATEWAY_KEY")


def test_an_agent_that_asks_no_model_starts_without_the_gateway() -> None:
    Configured.asks = False

    found = readiness(Configured, settings(**MAILBOX))

    assert found.ready and found.agent is not None
    assert not start(Configured, settings(**MAILBOX)).asks_model()


def test_an_agent_that_asks_a_model_misses_the_gateway() -> None:
    Configured.asks = True

    found = readiness(Configured, settings(**MAILBOX))

    assert found.missing == GATEWAY
    with pytest.raises(
        ConfigError, match="echo misses settings: MAILBOX_AGENTS_GATEWAY"
    ):
        start(Configured, settings(**MAILBOX))


def test_the_gateway_is_named_with_the_mailbox_service() -> None:
    Configured.asks = True

    found = readiness(Configured, settings())

    assert found.missing == (
        "MAILBOX_AGENTS_SERVICE_URL",
        "MAILBOX_AGENTS_SERVICE_TOKEN",
        *GATEWAY,
    )


class Circling(Echo):
    """Waits for keywords that start with its own."""

    def waits_for(self, keyword: str) -> bool:
        return keyword.startswith(self.keyword)


def test_an_agent_that_waits_for_its_own_keyword_is_not_ready() -> None:
    found = readiness(Circling, settings(**MAILBOX))

    assert not found.ready
    assert found.problem == "the list of echo waits for the agent's own keyword"
