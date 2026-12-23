"""A NUL in what a request carries, on PostgreSQL, which takes none in a
text: no input of the API or of the pages answers a failure of the
service, and the audit keeps what it keeps on SQLite."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.data.models import Message

from ..nul_helpers import (
    World,
    refused_connect_is_audited,
    the_round_of_the_webhooks_goes_on,
    walk_the_api,
    walk_the_pages,
)
from ..postgres_helpers import role

pytestmark = pytest.mark.usefixtures("master_key")


@pytest.fixture
def world(messages: list[Message], tmp_path: Path) -> Iterator[World]:
    password = tmp_path / "database_password"
    with role() as server:
        password.write_text(server.password, encoding="utf-8")
        built = World(
            messages,
            storage="postgres",
            data_dir=tmp_path,
            database_url=(
                f"postgresql://{server.role}@{server.host}:{server.port}"
                f"/{server.database}"
            ),
            database_password_file=password,
            database_tls="off",
        )
        yield built
        built.services.close()


def test_a_nul_in_any_input_of_the_api_is_no_failure(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(world.app, raise_server_exceptions=False) as client:
        assert walk_the_api(world, client, monkeypatch).failed == []


def test_a_nul_in_any_input_of_the_pages_is_no_failure(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(world.app, raise_server_exceptions=False) as client:
        assert walk_the_pages(world, client, monkeypatch).failed == []


def test_a_refused_connect_with_a_nul_is_in_the_audit(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    refused_connect_is_audited(world, caplog)


async def test_a_webhook_for_an_account_with_a_nul_ends_no_round(world: World) -> None:
    await the_round_of_the_webhooks_goes_on(world)
