"""The daily limit of model calls counts the calls under way, so calls made
at once cannot pass it."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from benethos_mailbox_agents.contract import Limits
from benethos_mailbox_agents.errors import GatewayUnavailableError, LimitReachedError
from benethos_mailbox_agents.llm.gateway import Reply
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.model import Calls, InFlight, start_of_day

from ..agents_fake import ACCOUNT
from ..agents_helpers import wired

T = TypeVar("T", bound=BaseModel)


class Answer(BaseModel):
    label: str


class Late:
    """A gateway that answers once it is let go, counting the calls that
    reached it. With ``away`` it fails instead."""

    model = "alias"

    def __init__(self, away: bool = False) -> None:
        self.asked = 0
        self.away = away
        self.go = asyncio.Event()

    async def ask(self, *, system: str, content: str, schema: type[T]) -> Reply[T]:
        self.asked += 1
        await self.go.wait()
        if self.away:
            raise GatewayUnavailableError("the gateway is away")
        return Reply(
            value=schema.model_validate({"label": "match"}),
            model="reported-model",
            tokens_in=1,
            tokens_out=1,
            duration_ms=1,
            request={},
            answer={},
        )


async def _ask_at_once(
    tmp_path: Path, gateway: Late, in_flight: InFlight, count: int
) -> tuple[list[object], int]:
    """``count`` calls of as many messages started at once against a
    limit of 5 a day. Answers what each ended in and the stored calls."""
    async with wired(tmp_path) as world:
        calls = [
            Calls(
                gateway=gateway,
                store=world.store,
                ref=MessageRef(account_id=ACCOUNT, message_id=f"m{n}"),
                limits=Limits(model_calls_per_message=1, model_calls_per_day=5),
                prompt_version="p1",
                retention_days=0,
                now=world.clock,
                in_flight=in_flight,
            )
            for n in range(count)
        ]
        tasks = [
            asyncio.create_task(
                one.ask(system="s", content="c", schema=Answer, evidence=())
            )
            for one in calls
        ]
        await asyncio.sleep(0)
        gateway.go.set()
        ended = await asyncio.gather(*tasks, return_exceptions=True)
        return ended, world.store.model_calls_since(start_of_day(world.clock()))


async def test_eight_calls_at_once_against_a_limit_of_five_make_five(
    tmp_path: Path,
) -> None:
    gateway, in_flight = Late(), InFlight()

    ended, stored = await _ask_at_once(tmp_path, gateway, in_flight, 8)

    assert gateway.asked == 5
    assert stored == 5
    refused = [e for e in ended if isinstance(e, LimitReachedError)]
    assert len(refused) == 3
    assert all(e.per_day for e in refused)
    assert in_flight.count == 0


async def test_a_call_that_fails_is_no_longer_under_way(tmp_path: Path) -> None:
    gateway, in_flight = Late(away=True), InFlight()

    ended, stored = await _ask_at_once(tmp_path, gateway, in_flight, 3)

    assert all(isinstance(e, GatewayUnavailableError) for e in ended)
    assert stored == 0
    assert in_flight.count == 0


def test_a_budget_day_starts_at_midnight_in_utc() -> None:
    late = datetime(2026, 12, 13, 23, 59, 59, 999999, tzinfo=UTC)
    found = start_of_day(late)
    assert found == datetime(2026, 12, 13, tzinfo=UTC)
    assert found.tzinfo is UTC
