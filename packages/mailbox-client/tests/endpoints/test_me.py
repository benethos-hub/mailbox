"""The caller and its accounts, read from /v1/me, the same for both clients."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from benethos_mailbox_client import (
    Marks,
    Me,
    MeAccount,
    MeConnection,
    Permissions,
    Sending,
)

from .api_fake import ME, FakeApi


async def test_me(make_client: Callable) -> None:
    api = FakeApi(ME)
    me = await make_client(api).get_me()
    assert api.call() == ("GET", "/v1/me", {}, None)
    assert me == Me(
        user_id="usr_1",
        name="me",
        accounts=[
            MeAccount(
                id="acc_1",
                email="me@example.com",
                display_name="Me",
                operations=frozenset({"list_messages"}),
                warnings=frozenset({"reads_and_sends"}),
                sending=(Sending(("a@x.example",), 5, 4),),
                capabilities=frozenset({"read_state"}),
                marks=Marks(read=frozenset({"$draft"})),
                status="needs_reauth",
                last_sync_at=datetime(2026, 10, 1, 8, 0, tzinfo=UTC),
                attention=True,
            ),
            MeAccount(
                id="acc_2",
                email="two@example.com",
                display_name=None,
                operations=frozenset(),
                warnings=frozenset(),
            ),
        ],
        operations=frozenset({"list_users"}),
    )


async def test_list_permissions(make_client: Callable) -> None:
    api = FakeApi(
        {
            "groups": {"mail.read": ["list_messages", "get_message"]},
            "service": ["users.manage"],
        }
    )
    found = await make_client(api).list_permissions()
    assert api.call() == ("GET", "/v1/permissions", {}, None)
    assert found == Permissions(
        groups={"mail.read": ("list_messages", "get_message")},
        service=("users.manage",),
    )


async def test_me_names_the_connection(make_client: Callable) -> None:
    connection = {
        "app_id": "app-1",
        "app_name": "Reader app",
        "resources": ["https://mcp.example.org/mcp"],
    }
    me = await make_client(FakeApi({**ME, "connection": connection})).get_me()
    assert me.connection == MeConnection(
        app_id="app-1",
        app_name="Reader app",
        resources=("https://mcp.example.org/mcp",),
    )


async def test_me_without_a_connection(make_client: Callable) -> None:
    assert (
        await make_client(FakeApi({**ME, "connection": None})).get_me()
    ).connection is None
    assert (await make_client(FakeApi(ME)).get_me()).connection is None


async def test_me_names_the_addresses_to_fetch_from(make_client: Callable) -> None:
    urls = ["https://files.example.org/shared/", "http://127.0.0.1:8080/files/"]
    me = await make_client(FakeApi({**ME, "attach_urls": urls})).get_me()
    assert me.attach_urls == tuple(urls)
    # A service that sends none: no address.
    assert (await make_client(FakeApi(ME)).get_me()).attach_urls == ()


async def test_me_reads_the_own_description(make_client: Callable) -> None:
    text = "Reads the mail of the night shift"
    me = await make_client(FakeApi({**ME, "description": text})).get_me()
    assert me.description == text
    # A service that sends none: none.
    assert (await make_client(FakeApi(ME)).get_me()).description is None
