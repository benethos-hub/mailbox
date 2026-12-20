"""The interval and the watching of the sync worker while the service
runs (docs/mailbox-service/concept/settings.md): each round asks them when
it begins, 0 switches the syncing off and a number on again, and the
status shows a worker switched off as one that never ran."""

from __future__ import annotations

from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.sync.worker import OFF_LOOK, SyncWorker

from ...conftest import CHEAP, bearer_for


class _StopError(Exception):
    pass


class _Recorder:
    """Stands in for the task group of the watchers."""

    def __init__(self) -> None:
        self.started: list[str] = []

    def start_soon(self, function: object, account: str) -> None:
        self.started.append(account)


async def test_each_round_has_the_pause_it_began_with(
    imap_services: Services,
) -> None:
    interval = [300.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 1:
            interval[0] = 0
        elif len(slept) == 2:
            interval[0] = 120
        else:
            raise _StopError

    worker = SyncWorker(
        imap_services.adapters,
        imap_services.sync,
        interval=lambda: interval[0],
        sleep=sleep,
        activity=imap_services.activity,
    )
    with pytest.RaisesGroup(_StopError):
        await worker.run()
    # Off, the worker looks again after a short pause.
    assert slept == [300.0, OFF_LOOK, 120.0]


async def test_an_interval_of_zero_while_running_and_back(
    imap_services: Services,
    imap_account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    synced: list[str] = []

    async def sync_account(account_id: str) -> Any:
        synced.append(account_id)

    monkeypatch.setattr(imap_services.sync, "sync_account", sync_account)
    interval = [300.0]
    worker = SyncWorker(
        imap_services.adapters, imap_services.sync, interval=lambda: interval[0]
    )
    await worker.poll()
    assert synced == [imap_account_id]
    interval[0] = 0
    assert worker.state() is None
    await worker.poll()
    worker.take_up(imap_account_id)
    assert synced == [imap_account_id]
    interval[0] = 60
    await worker.poll()
    assert synced == [imap_account_id, imap_account_id]
    state = worker.state()
    assert state is not None and state.interval == 60


async def test_watching_switched_off_ends_the_watchers_at_the_next_round(
    imap_services: Services,
    imap_account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def waits(*args: object) -> None:
        await anyio.sleep_forever()

    async def done(*args: object) -> None:
        return None

    monkeypatch.setattr(imap_services.adapters, "call", waits)
    monkeypatch.setattr(imap_services.adapters, "abilities", done)
    monkeypatch.setattr(imap_services.sync, "sync_account", done)
    push = [True]
    worker = SyncWorker(
        imap_services.adapters,
        imap_services.sync,
        interval=300,
        push=lambda: push[0],
    )
    # Without the end at the round the watcher would wait for ever.
    with anyio.fail_after(2):
        async with anyio.create_task_group() as watchers:
            watchers.start_soon(worker.watch, imap_account_id)
            await anyio.wait_all_tasks_blocked()
            push[0] = False
            await worker.poll(_Recorder())  # type: ignore[arg-type]
    state = worker.state()
    assert state is not None and state.watching == frozenset()
    # Switched on, the next round starts a watcher again.
    push[0] = True
    recorder = _Recorder()
    await worker.poll(recorder)  # type: ignore[arg-type]
    assert recorder.started == [imap_account_id]


def test_the_status_shows_a_worker_switched_off_as_none() -> None:
    services = build_services(
        Settings(storage="memory", sync_interval=300), password_hasher=CHEAP
    )
    client = TestClient(create_app(services.settings.live.start, services))
    reader = bearer_for(services, Grant(accounts=["*"], allow=["accounts.read"]))
    assert client.get("/v1/status", headers=reader).json()["worker"]["interval"] == 300
    services.settings.live.set("sync_interval", 0, HOST)
    assert client.get("/v1/status", headers=reader).json()["worker"] is None
    services.settings.live.set("sync_interval", 60, HOST)
    assert client.get("/v1/status", headers=reader).json()["worker"]["interval"] == 60
