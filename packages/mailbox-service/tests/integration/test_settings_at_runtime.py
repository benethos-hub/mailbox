"""A setting of connected apps changed while the service runs applies to
the next call, without the services built anew: the addresses served,
the hosts an app may go back to, this computer, and the second factor
(concept 7.10). Through the services the assembly builds, the
authorization server in memory, and from the command line beside them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.cli import main
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.auth.connections import (
    OTHER_ADDRESS,
    ConnectionRefusedError,
)
from benethos_mailbox_service.domain.connect.service import (
    NO_AUDIENCE,
    Ask,
    Leave,
    Missing,
    Refused,
)
from benethos_mailbox_service.domain.rights import Access, permissions

from ..clocks import Clock
from ..conftest import ADMIN, CHEAP, UI_PASSWORD, admin_access

MCP = "https://mcp.example.org/mcp"
ADDED = "https://mcp-added.example.org/mcp"
BACK = "https://claude.ai/api/mcp/auth_callback"


class Served:
    """A service on the settings ``named``, an app and a user who may
    connect."""

    def __init__(self, back: str = BACK, **named: Any) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("An app", (back,), "app-1")
        chosen = Settings.model_validate(
            {
                "storage": "memory",
                "sync_interval": 0,
                "connect_resources": [MCP],
                "connect_second_factor": False,
                **named,
            }
        )
        self.services: Services = build_services(
            chosen, password_hasher=CHEAP, authorization=self.server
        )
        user = self.services.users.create_user(
            ADMIN, "connecting", [], [], service=[permissions.ADMIN], ui_sign_in=True
        )
        self.access: Access = admin_access(user.id, user.name)

    def change(self, name: str, value: Any) -> None:
        self.services.settings.live.set(name, value, HOST)

    async def with_password(self) -> None:
        await self.services.auth.passwords.set(
            self.access.user_id, self.access.name, UI_PASSWORD, must_change=False
        )

    async def allow(self, *asked: str) -> Ask | Refused | Missing | Leave:
        await self.with_password()
        connect = self.services.connect
        assert connect is not None
        challenge = self.server.start_consent("app-1", self.access.user_id, asked)
        return await connect.consent(self.access, challenge)

    async def sign_in(self) -> Leave | Refused | Missing:
        await self.with_password()
        connect = self.services.connect
        assert connect is not None
        challenge = self.server.start_sign_in("app-1")
        return await connect.sign_in(self.access, challenge)

    async def presented(self, audience: str) -> Access:
        await self.with_password()
        consent = self.server.start_consent("app-1", self.access.user_id)
        await self.server.accept_consent(consent, ("mail",), (audience,))
        token = self.server.issue(self.access.user_id, "app-1", (audience,))
        return await self.services.auth.connected.authenticate(token.get_secret_value())


async def test_an_address_added_is_served_at_the_next_consent() -> None:
    served = Served()
    assert await served.allow(ADDED) == Refused(NO_AUDIENCE)
    served.change("connect_resources", [ADDED])
    step = await served.allow(ADDED)
    assert isinstance(step, Ask) and step.audience == ADDED


async def test_a_token_for_an_address_added_then_removed() -> None:
    served = Served()
    with pytest.raises(ConnectionRefusedError) as before:
        await served.presented(ADDED)
    assert before.value.reason == OTHER_ADDRESS
    served.change("connect_resources", [ADDED])
    taken = await served.presented(ADDED)
    assert taken.connection == "app-1"
    served.services.settings.live.reset("connect_resources", HOST)
    # Kept thirty seconds once it held, and still refused at once.
    with pytest.raises(ConnectionRefusedError) as after:
        await served.presented(ADDED)
    assert after.value.reason == OTHER_ADDRESS


async def test_a_host_added_lets_its_app_sign_in() -> None:
    served = Served(back="https://app.example.org/back")
    assert isinstance(await served.sign_in(), Refused)
    served.change("connect_redirect_hosts", ["app.example.org"])
    assert not isinstance(await served.sign_in(), Refused)


async def test_this_computer_switched_on_lets_its_app_sign_in() -> None:
    served = Served(back="http://127.0.0.1:3000/back")
    assert isinstance(await served.sign_in(), Refused)
    served.change("connect_loopback", True)
    assert not isinstance(await served.sign_in(), Refused)


async def test_a_second_factor_switched_on_refuses_the_next_call() -> None:
    served = Served()
    assert (await served.presented(MCP)).connection == "app-1"
    served.change("connect_second_factor", True)
    with pytest.raises(ConnectionRefusedError):
        await served.presented(MCP)


@pytest.mark.usefixtures("master_key")
def test_a_change_on_the_host_reaches_a_running_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: Clock
) -> None:
    """``settings set`` beside a built service on the same database: the
    service sees it once its seconds passed and the counter moved."""
    for name in ("DATA_DIR", "STORAGE", "KEY_PROVIDER"):
        monkeypatch.delenv(f"MAILBOX_SERVICE_{name}", raising=False)
    named = tmp_path / "service.env"
    named.write_text(
        "MAILBOX_SERVICE_STORAGE=sqlite\nMAILBOX_SERVICE_DATA_DIR=data\n",
        encoding="utf-8",
    )
    settings = Settings(storage="sqlite", data_dir=tmp_path / "data")
    services = build_services(settings, password_hasher=CHEAP, clock=clock)
    live = services.settings.live
    assert live.current().connect_loopback is False
    args = ["settings", "set", "connect_loopback", "true", "--env-file", str(named)]
    assert main(args) == 0
    clock.tick(seconds=2)
    assert live.current().connect_loopback is False
    clock.tick(seconds=4)
    assert live.current().connect_loopback is True
