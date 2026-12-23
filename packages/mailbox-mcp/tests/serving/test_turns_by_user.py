"""The turns of the files go round by the user the door let in, whichever
session a call comes through."""

from __future__ import annotations

import threading
import time
from typing import Any

import anyio
import httpx
import pytest

from benethos_mailbox_mcp.tools import handover
from benethos_mailbox_mcp.tools.turns import Turns

from ..attachment_helpers import URL
from ..attachment_helpers import serving as attachment
from ..callers_helpers import ALICE, BOB, Service, app_of, connected
from .http_helpers import serving

FILE = {
    "account_id": "acc_1",
    "message_id": "msg_1",
    "attachment_id": "att_0",
    "as_file": True,
}


class WithFile(Service):
    """One attachment, held back until ``free``."""

    def __init__(self) -> None:
        super().__init__()
        self.free = threading.Event()
        self._file = attachment(b"data", "application/zip", "a.zip")

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != URL:
            return await super().__call__(request)
        token = request.headers["authorization"].removeprefix("Bearer ")
        self.calls.append((token, URL))
        while not self.free.is_set():
            await anyio.sleep(0.01)
        return self._file(request)


class Counted(Turns):
    """How many asked for a turn."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = 0

    async def take(self, who: str) -> None:
        self.asked += 1
        await super().take(who)


async def _until(done: Any) -> None:
    end = time.monotonic() + 10
    while not done():
        assert time.monotonic() < end, "it did not come to that"
        await anyio.sleep(0.01)


async def test_a_users_second_file_waits_behind_another_users_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, turns = WithFile(), Counted()
    monkeypatch.setattr(handover, "_ONE_FILE", turns)

    def fetched() -> list[str]:
        return [token for token, path in service.calls if path == URL]

    async def ask(client: Any) -> None:
        assert not (await client.call_tool("get_attachment", FILE)).is_error

    with serving(app_of(service)) as url:
        async with (
            connected(url, ALICE) as alice,
            connected(url, ALICE) as again,
            connected(url, BOB) as bob,
            anyio.create_task_group() as tasks,
        ):
            tasks.start_soon(ask, alice)
            await _until(lambda: fetched() == [ALICE])
            for asked, client in ((2, again), (3, bob)):
                tasks.start_soon(ask, client)
                await _until(lambda n=asked: turns.asked == n)
            service.free.set()
    assert fetched() == [ALICE, BOB, ALICE]
