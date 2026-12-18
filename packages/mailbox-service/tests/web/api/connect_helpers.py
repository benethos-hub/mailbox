"""A service with an authorization server in memory, and a user who
connects apps to it, for the tests of the API."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer

from ...conftest import ADMIN, CHEAP, admin_bearer

MCP = "https://mcp.example.org/mcp"


class Connected:
    def __init__(self, **settings: Any) -> None:
        self.server = MemoryAuthorizationServer()
        chosen = Settings(
            storage="memory",
            sync_interval=0,
            connect_resources=[MCP],
            connect_second_factor=False,
            **settings,
        )
        self.services: Services = build_services(
            chosen, password_hasher=CHEAP, authorization=self.server
        )
        admin_bearer(self.services)
        user = self.services.users.create_user(ADMIN, "reader", [], [], ui_sign_in=True)
        self.user_id = user.id
        self.services.auth.passwords.keep(user.id, "hashed", must_change=False)
        self.client = TestClient(create_app(chosen, self.services))

    def bearer(self, app_id: str = "app-1") -> dict[str, str]:
        self.server.register(app_id, ("https://claude.example/back",), app_id)
        consent = self.server.start_consent(app_id, self.user_id)
        asyncio.run(self.server.accept_consent(consent, ("mail",), (MCP,)))
        token = self.server.issue(self.user_id, app_id, (MCP,))
        return {"Authorization": f"Bearer {token.get_secret_value()}"}
