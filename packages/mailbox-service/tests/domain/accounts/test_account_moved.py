"""An account moved to another server while an operation still holds its
former adapter: the new credential goes to the new server alone, and what
the former adapter goes through says nothing about the account."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import anyio
import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import AccountStatus, ProviderType
from benethos_mailbox_service.data.protocols.http import ApiClient, ServerClient
from benethos_mailbox_service.data.protocols.imap import ImapSession
from benethos_mailbox_service.data.providers import (
    CredentialReader,
    ProviderSettings,
    Reads,
    Timing,
)
from benethos_mailbox_service.data.providers.imap import ImapProvider
from benethos_mailbox_service.errors import AccountChangedError

from ...conftest import ADMIN, create_account, set_master_key
from ...imap_fake import FakeMailBox

OLD, NEW = "old.example.org", "new.example.org"


class Server(FakeMailBox):
    """A server that keeps the passwords it was sent."""

    def __init__(self, password: str) -> None:
        super().__init__(password)
        self.sent: list[str] = []

    def login(self, username: str, password: str) -> bytes:
        self.sent.append(password)
        return super().login(username, password)


class World:
    def __init__(self) -> None:
        self.servers = {OLD: Server("first"), NEW: Server("second")}

        def connect(server: Any, timeout: float) -> FakeMailBox:
            return self.servers[server.host](server, timeout)

        def factory(
            kind: ProviderType,
            settings: ProviderSettings,
            credentials: CredentialReader,
        ) -> Reads:
            return ImapProvider(
                settings,
                credentials,
                session_factory=lambda s: ImapSession(s, client_factory=connect),
                timing=Timing(sleep=lambda seconds: None),
            )

        self.services: Services = build_services(
            Settings(storage="memory"), provider_factory=factory
        )
        self.services.vault.initialize()
        self.account_id = create_account(
            self.services.accounts,
            ProviderType.IMAP,
            "me@example.org",
            settings={"host": OLD, "username": "me@example.org"},
            credentials={"password": SecretStr("first")},
        ).id

    async def move(self) -> None:
        await self.services.accounts.update(
            ADMIN,
            self.account_id,
            settings={"host": NEW},
            credentials={"password": SecretStr("second")},
        )

    def moved(self) -> bool:
        stored = self.services.repositories.accounts.settings(self.account_id)
        return stored["host"] == NEW

    async def call(self, operation: Callable[[Reads], Any]) -> Any:
        return await self.services.adapters.call(self.account_id, operation)

    def settled(self) -> None:
        """The old server saw the old password alone, the account works."""
        assert set(self.servers[OLD].sent) == {"first"}
        assert set(self.servers[NEW].sent) == {"second"}
        account = self.services.accounts.get(ADMIN, self.account_id)
        assert account.status is AccountStatus.CONNECTED
        kinds = [
            e.record.type
            for e in self.services.changes.after([self.account_id], 0, limit=50)
        ]
        assert "account.needs_reauth" not in kinds


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    set_master_key(monkeypatch)
    return World()


async def test_a_later_step_of_the_former_adapter_gets_no_new_credential(
    world: World,
) -> None:
    async def two_steps(adapter: Reads) -> None:
        await adapter.list_folders()
        await world.move()
        await adapter.list_folders()

    with pytest.raises(AccountChangedError):
        await world.call(two_steps)
    world.settled()


async def test_a_retry_inside_a_step_gets_no_new_credential(world: World) -> None:
    """The old server holds a step until the change is stored, then drops
    the connection: the step logs in again by itself."""
    old, stored = world.servers[OLD], threading.Event()
    real = old.list_folders

    def held(*args: Any) -> Any:
        old.list_folders = real  # type: ignore[method-assign]
        assert stored.wait(5)
        raise OSError("connection reset")

    refused = []

    async def read() -> None:
        with pytest.raises(AccountChangedError) as caught:
            await world.call(lambda p: p.list_folders())
        refused.append(caught.value)

    async def tell() -> None:
        while not world.moved():
            await anyio.sleep(0.001)
        stored.set()

    old.list_folders = held  # type: ignore[method-assign]
    async with anyio.create_task_group() as tasks:
        tasks.start_soon(read)
        await anyio.sleep(0.02)
        tasks.start_soon(tell)
        tasks.start_soon(world.move)
    assert len(refused) == 1
    world.settled()


async def test_a_change_that_is_not_stored_leaves_the_account_working(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*args: Any) -> None:
        raise RuntimeError("the disk is full")

    with monkeypatch.context() as patched:
        patched.setattr(world.services.vault, "store", fails)
        with pytest.raises(RuntimeError):
            await world.move()
    await world.call(lambda p: p.list_folders())


async def test_a_request_on_a_closed_client_is_refused_as_ours() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    api, server = ApiClient(transport=transport), ServerClient(transport=transport)
    await api.close()
    await server.close()
    for client in (api, server):
        with pytest.raises(AccountChangedError):
            await client.request("GET", "https://mail.example.org/x")
    with pytest.raises(AccountChangedError):
        async with server.lines("https://mail.example.org/events", wait=1):
            pass
