"""Two MCP addresses set: the address a connection's token is for is
the one the app asked for, through the consent of the domain, the
authorization server in memory."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.domain.connect.service import (
    NO_AUDIENCE,
    Ask,
    Leave,
    Missing,
    Refused,
)
from benethos_mailbox_service.domain.rights import Access, permissions

from ...conftest import ADMIN, CHEAP, UI_PASSWORD, admin_access

ONE = "https://mcp-one.example.org/mcp"
TWO = "https://mcp-two.example.org/mcp"
BACK = "https://claude.ai/api/mcp/auth_callback"


class Served:
    def __init__(self, *resources: str) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("An app", (BACK,), "app-1")
        chosen = Settings(
            storage="memory",
            sync_interval=0,
            connect_resources=list(resources),
            connect_second_factor=False,
        )
        self.services: Services = build_services(
            chosen, password_hasher=CHEAP, authorization=self.server
        )
        user = self.services.users.create_user(
            ADMIN, "connecting", [], [], service=[permissions.ADMIN], ui_sign_in=True
        )
        self.access: Access = admin_access(user.id, user.name)

    async def allow(self, *asked: str) -> Ask | Refused | Missing | Leave:
        await self.services.auth.passwords.set(
            self.access.user_id, self.access.name, UI_PASSWORD, must_change=False
        )
        connect = self.services.connect
        assert connect is not None
        challenge = self.server.start_consent("app-1", self.access.user_id, asked)
        step = await connect.consent(self.access, challenge)
        if not isinstance(step, Ask):
            return step
        await connect.decide(self.access, challenge, allow=True)
        return step


async def test_the_app_asking_the_second_gets_a_token_for_the_second() -> None:
    served = Served(ONE, TWO)
    step = await served.allow(TWO)
    assert isinstance(step, Ask) and step.audience == TWO
    assert served.server.accepted == [(served.access.user_id, "app-1", (TWO,))]


@pytest.mark.parametrize(
    "asked", [(), ("https://other.example.org/mcp",)], ids=["none", "another"]
)
async def test_with_two_set_an_app_asking_none_of_them_is_refused(
    asked: tuple[str, ...],
) -> None:
    served = Served(ONE, TWO)
    assert await served.allow(*asked) == Refused(NO_AUDIENCE)
    assert served.server.accepted == []
    assert served.server.refused == [NO_AUDIENCE]


async def test_with_one_set_an_app_asking_none_gets_that_one() -> None:
    served = Served(ONE)
    step = await served.allow()
    assert isinstance(step, Ask) and step.audience == ONE
    assert served.server.accepted == [(served.access.user_id, "app-1", (ONE,))]
