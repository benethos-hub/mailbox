"""The authorization server of connected apps, chosen where the service
is assembled: none without the setting, Hydra with it."""

from __future__ import annotations

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.assembly.providers import build_authorization
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import (
    HydraAuthorizationServer,
    MemoryAuthorizationServer,
)

CONNECT = {
    "connect_server": "hydra",
    "connect_admin_url": "http://hydra:4445",
    "connect_allow_http": True,
    "connect_resources": ["https://mcp.example.org/mcp"],
    "public_url": "https://mail.example.org",
}


def test_without_the_setting_there_is_no_server() -> None:
    assert build_authorization(Settings(storage="memory")) is None
    services = build_services(Settings(storage="memory", sync_interval=0))
    assert services.authorization is None
    services.close()


async def test_with_it_hydra_is_built_and_closed_with_the_services() -> None:
    settings = Settings(storage="memory", sync_interval=0, **CONNECT)
    assert isinstance(build_authorization(settings), HydraAuthorizationServer)
    services = build_services(settings)
    assert isinstance(services.authorization, HydraAuthorizationServer)
    await services.aclose()


async def test_a_server_handed_in_replaces_the_one_of_the_settings() -> None:
    settings = Settings(storage="memory", sync_interval=0, **CONNECT)
    memory = MemoryAuthorizationServer()
    services = build_services(settings, authorization=memory)
    assert services.authorization is memory
    await services.aclose()
