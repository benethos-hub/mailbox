from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import re
import warnings
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from mcp import Client, MCPDeprecationWarning
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_mcp.errors import (
    ApiError,
    ConfigurationError,
    ServiceTimeoutError,
    ServiceUnavailableError,
    ToolError,
)
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.serving.instance import Instance
from benethos_mailbox_mcp.tools import (
    MAX_LIMIT,
    TOOLS,
    calling,
    client,
    reading,
    writing,
)

from .repository_helpers import ROOT
from .rights_helpers import EVERY_OPERATION

READ = ["get_message", "list_all_messages", "list_folders", "list_messages"]
ME = {
    "user_id": "usr_1",
    "name": "Claude",
    "accounts": [
        {
            "id": "acc_1",
            "email": "me@example.com",
            "display_name": "Me",
            "operations": [*READ, "create_draft"],
        }
    ],
    "operations": [],
}


# --- which tools exist ----------------------------------------------------------------


async def names(operations: list[str]) -> set[str]:
    return {tool.name for tool in await server.build_server(operations).list_tools()}


async def test_only_what_the_token_may_do() -> None:
    assert await names([]) == {"list_accounts", "server_status"}
    assert await names(READ) == {
        "list_accounts",
        "server_status",
        "list_folders",
        "search_messages",
        "get_message",
    }


async def test_read_tools_are_marked_read_only() -> None:
    for tool in await server.build_server(READ).list_tools():
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True


async def test_allowed_operations_from_me(api: Callable) -> None:
    api(routes={"/v1/me": {**ME, "operations": ["list_users"]}})
    assert await server.allowed_operations() == {*READ, "create_draft", "list_users"}


async def test_the_start_warns_who_may_read_and_send_anywhere(
    api: Callable, caplog: pytest.LogCaptureFixture
) -> None:
    account = {**ME["accounts"][0], "warnings": ["read_and_send_anywhere"]}  # type: ignore[index]
    api(routes={"/v1/me": {**ME, "accounts": [account]}})
    await server.allowed_operations()
    assert "me@example.com: this token can read mail and send it" in caplog.text


# --- the tools through the server -----------------------------------------------------


async def test_whats_new_needs_a_change_right() -> None:
    assert "whats_new" not in await names(READ)
    assert "whats_new" in await names(["list_all_changes"])
    assert "whats_new" in await names(["list_changes"])


async def test_a_tool_call_through_the_server(api: Callable) -> None:
    api(routes={"/v1/accounts/acc_1/folders": [
        {"id": "f1", "name": "Inbox", "role": "inbox", "unread": 2, "total": 5}
    ]})  # fmt: skip
    result = await server.build_server(READ).call_tool(
        "list_folders", {"account_id": "acc_1"}
    )
    assert "Inbox" in json.dumps(result, default=str)


@pytest.mark.parametrize(
    ("tool", "arguments", "field"),
    [
        ("search_messages", {"limit": 0}, "limit"),
        ("search_messages", {"limit": MAX_LIMIT + 1}, "limit"),
        ("whats_new", {"limit": reading.MAX_CHANGES + 1}, "limit"),
        (
            "get_message",
            {"account_id": "acc_1", "message_id": "m", "max_chars": 199},
            "max_chars",
        ),
        (
            "get_attachment",
            {
                "account_id": "acc_1",
                "message_id": "m",
                "attachment_id": "a",
                "pages": reading.MAX_PAGES + 1,
            },
            "pages",
        ),
        (
            "update_messages",
            {"account_id": "acc_1", "message_ids": [], "unread": True},
            "message_ids",
        ),
        (
            "update_messages",
            {
                "account_id": "acc_1",
                "message_ids": [f"m{n}" for n in range(writing.MAX_BATCH + 1)],
                "unread": True,
            },
            "message_ids",
        ),
        ("create_folder", {"account_id": "acc_1", "name": "x" * 201}, "name"),
        (
            "update_folder",
            {"account_id": "acc_1", "folder_id": "f", "name": "x" * 201},
            "name",
        ),
        (
            "send_message",
            {
                "account_id": "acc_1",
                "to": [f"r{n}@example.com" for n in range(101)],
                "subject": "s",
                "text": "t",
            },
            "to",
        ),
    ],
)
async def test_the_server_refuses_arguments_out_of_bounds(
    api: Callable, tool: str, arguments: dict[str, object], field: str
) -> None:
    """The bounds live in the tools' signatures: the server checks them
    before a tool runs, and nothing reaches the service."""
    fake = api([])
    with pytest.raises(SdkToolError, match=rf"(?s)validation error.*\n{field}\n"):
        await server.build_server(EVERY_OPERATION).call_tool(tool, arguments)
    assert fake.calls == []


def test_a_deprecated_use_of_the_sdk_fails_a_test() -> None:
    """The suite turns the SDK's deprecation warning into an error, so a
    use it will drop is seen before it is gone."""
    with pytest.raises(MCPDeprecationWarning):
        warnings.warn("going", MCPDeprecationWarning, stacklevel=1)


# --- what a client receives ---------------------------------------------------------


def _through(fake: Callable[[httpx.Request], httpx.Response]) -> Client:
    """The SDK's own client on a server whose service is ``fake``."""

    def connect() -> MailboxClient:
        return MailboxClient(
            "https://mail.test", "tok", transport=httpx.MockTransport(fake)
        )

    return Client(server.build_server(EVERY_OPERATION, connect))


async def test_an_empty_list_reaches_a_client_as_its_text(api: Callable) -> None:
    """A client that reads only the text sees an empty list, not nothing."""
    fake = api(routes={"/v1/me": {**ME, "accounts": []}})
    async with _through(fake) as client:
        result = await client.call_tool("list_accounts", {})
    assert not result.is_error
    assert [block.text for block in result.content] == ["[]"]
    assert result.structured_content == {"result": []}


async def test_an_optional_text_argument_keeps_the_word_null(api: Callable) -> None:
    """The word a client sends is the word the service gets, also "null"."""
    fake = api(routes={"/v1/accounts/acc_1/messages": {"items": []}})
    async with _through(fake) as client:
        result = await client.call_tool(
            "search_messages", {"account_id": "acc_1", "subject": "null"}
        )
    assert not result.is_error
    [call] = [c for c in fake.calls if c.path.endswith("/messages")]
    assert call.params["subject"] == "null"


# --- the client of each server -----------------------------------------------------


def test_a_tool_outside_a_server_has_no_client() -> None:
    with pytest.raises(RuntimeError, match="no REST client"):
        client()


async def test_each_server_has_a_client_of_its_own() -> None:
    """Two servers in one process, such as in tests or behind a reload,
    share no client. The MCP library runs a tool in the context of the
    transport that read the call, not of the lifespan: here a context of
    its own, empty. Each server closes its client when it stops."""
    asked: list[str] = []
    made: list[MailboxClient] = []

    def connect_to(host: str) -> Callable[[], MailboxClient]:
        def answer(request: httpx.Request) -> httpx.Response:
            # Each server asks the service's version as it starts.
            if request.url.path != "/v1/health":
                asked.append(request.url.host)
            return httpx.Response(200, json=ME)

        def connect() -> MailboxClient:
            made.append(
                MailboxClient(
                    f"https://{host}", "tok", transport=httpx.MockTransport(answer)
                )
            )
            return made[-1]

        return connect

    first = server.build_server(READ, connect_to("one.test"))
    second = server.build_server(READ, connect_to("two.test"))
    assert first.settings.lifespan is not None
    assert second.settings.lifespan is not None
    loop = asyncio.get_running_loop()
    async with first.settings.lifespan(first), second.settings.lifespan(second):
        for built in (first, second, first):
            call = built.call_tool("list_accounts", {})
            await loop.create_task(call, context=contextvars.Context())
    assert asked == ["one.test", "two.test", "one.test"]
    assert all(client._http.is_closed for client in made)


async def test_a_server_without_a_client_leaves_the_one_around(
    make_client: Callable,
) -> None:
    test = make_client(lambda _: httpx.Response(200, json=[]))
    with calling(None):
        assert client() is test
    own = MailboxClient(base_url="https://own.test", token="secret")
    with calling(own):
        assert client() is own
    assert client() is test
    await own.aclose()


# title, read-only, destructive, idempotent, open world
HINTS = {
    "list_accounts": ("List accounts", True, None, None, False),
    "list_folders": ("List folders", True, None, None, True),
    "search_messages": ("Search mail", True, None, None, True),
    "get_message": ("Read a message", True, None, None, True),
    "get_thread": ("Read a conversation", True, None, None, True),
    "whats_new": ("What is new", True, None, None, True),
    "get_attachment": ("Get an attachment", True, None, None, True),
    "share_attachment": ("Share an attachment", False, False, False, True),
    "update_messages": ("Change messages", False, True, True, True),
    "create_folder": ("Create a folder", False, False, False, True),
    "update_folder": ("Rename or move a folder", False, True, True, True),
    "list_drafts": ("List drafts", True, None, None, True),
    "create_draft": ("Write a draft", False, False, False, True),
    "update_draft": ("Replace a draft", False, True, True, True),
    "delete_draft": ("Delete a draft", False, True, True, True),
    "send_message": ("Send a mail", False, True, False, True),
    "send_draft": ("Send a draft", False, True, False, True),
    "list_outbox": ("List the outbox", True, None, None, True),
    "cancel_send": ("Cancel a queued send", False, False, True, True),
    "server_status": ("Server status", True, None, None, False),
}


README = Path(__file__).resolve().parents[1] / "README.md"
# The repository's README repeats the table short, for directories that
# read the tools from it.
ROOT_README = ROOT / "README.md"


@pytest.mark.parametrize("readme", [README, ROOT_README], ids=["package", "root"])
async def test_the_readme_lists_every_tool(readme: Path) -> None:
    """The tool table of the README, which the service's UI repeats, in
    the order of TOOLS, which the bundle's manifest follows too."""
    every = await server.build_server(EVERY_OPERATION).list_tools()
    tools = {tool.name for tool in every}
    listed = re.findall(r"^\| `(\w+)` \|", readme.read_text(encoding="utf-8"), re.M)
    assert set(listed) == tools
    assert listed == [tool.fn.__name__ for tool in TOOLS]


async def test_every_tool_carries_its_title_and_hints() -> None:
    tools = await server.build_server(EVERY_OPERATION).list_tools()
    assert {tool.name for tool in tools} == set(HINTS)
    for tool in tools:
        hints = tool.annotations
        assert hints is not None
        assert tool.title == hints.title
        found = (
            hints.title,
            hints.read_only_hint,
            hints.destructive_hint,
            hints.idempotent_hint,
            hints.open_world_hint,
        )
        assert found == HINTS[tool.name], tool.name
        assert len(tool.description or "") < 700, tool.name
        # No indentation of the docstring, on any Python version.
        lines = (tool.description or "").splitlines()
        assert lines and all(line == line.lstrip() for line in lines), tool.name


async def test_the_tools_that_attach_name_both_ways_alike() -> None:
    """Each tool that takes attachments and attach_from says the same of
    them, word for word."""
    said = (
        "attachments attaches new files, by content, path or URL, "
        "attach_from those of other mail."
    )
    tools = await server.build_server(EVERY_OPERATION).list_tools()
    attaching = [
        tool
        for tool in tools
        if {"attachments", "attach_from"} <= set(tool.input_schema["properties"])
    ]
    assert {tool.name for tool in attaching} == {
        "create_draft",
        "update_draft",
        "send_message",
    }
    for tool in attaching:
        assert said in " ".join((tool.description or "").split()), tool.name


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (
            ApiError(403, "recipient_not_allowed", "no grant allows a@x.example"),
            "recipient_not_allowed (HTTP 403)",
        ),
        (ServiceUnavailableError("gone"), "mailbox-service is not reachable"),
        (ServiceTimeoutError("slow"), "mailbox-service did not answer in time"),
        (ConfigurationError("no token"), "the REST client is not configured"),
        (ToolError("not an address: a@x.example"), "the arguments were refused"),
    ],
)
async def test_a_failed_tool_is_a_warning_without_its_arguments(
    caplog: pytest.LogCaptureFixture, error: Exception, said: str
) -> None:
    """Each error reaches the model as a ToolError with its message."""

    async def send_message(account_id: str, to: list[str]) -> str:
        raise error

    logged = server._logged(send_message, Instance())
    with pytest.raises(ToolError) as caught:
        await logged("acc_1", to=["a@x.example"])
    assert str(caught.value) == str(error)
    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert record.getMessage() == f"tool send_message failed: {said}"
    assert "a@x.example" not in caplog.text


async def test_a_tool_error_logs_its_kind(caplog: pytest.LogCaptureFixture) -> None:
    """A PDF that takes too long is no refused argument."""

    async def get_attachment() -> str:
        raise ToolError("took longer than 30 seconds", kind="the PDF took too long")

    with pytest.raises(ToolError):
        await server._logged(get_attachment, Instance())()
    [record] = caplog.records
    assert record.getMessage() == "tool get_attachment failed: the PDF took too long"


@pytest.mark.parametrize(
    ("status", "body", "said", "valid"),
    [
        (
            409,
            {"error": {"code": "conflict", "message": "the folder exists"}},
            "the folder exists (conflict, HTTP 409)",
            "yes",
        ),
        (
            422,
            {"detail": [{"loc": ["query", "q"], "msg": "String too long"}]},
            "query.q: String too long (validation_error, HTTP 422)",
            "yes",
        ),
        (
            429,
            {"error": {"code": "rate_limited", "message": "too many requests"}},
            "too many requests (rate_limited, HTTP 429)",
            "unknown",
        ),
        (
            501,
            {"error": {"code": "not_supported", "message": "no threads here"}},
            "no threads here (not_supported, HTTP 501)",
            "yes",
        ),
        (
            503,
            {"error": {"code": "service_unavailable", "message": "starting"}},
            "starting (service_unavailable, HTTP 503)",
            "unknown",
        ),
    ],
)
async def test_what_the_model_reads_of_an_error(
    api: Callable, status: int, body: dict[str, object], said: str, valid: str
) -> None:
    """A limit and a service not ready answer before the token is looked
    at: they say nothing of it."""
    api(body, status)
    held = Instance()
    logged = server._logged(reading.list_folders, held)
    with pytest.raises(ToolError) as caught:
        await logged("acc_1")
    assert str(caught.value) == said
    assert held.running.seen.token_valid == valid


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("delete_draft", {"account_id": "acc_1", "draft_id": ".."}),
        ("cancel_send", {"account_id": "acc_1", "job_id": "."}),
    ],
)
async def test_an_id_that_names_another_path_reaches_nothing(
    api: Callable, tool: str, arguments: dict[str, object]
) -> None:
    """The client refuses an id of ``.`` or ``..`` before any request: the
    URL would drop it and name the account instead of a draft or a send."""
    fake = api(None)
    with pytest.raises(SdkToolError, match=f"Error executing tool {tool}"):
        await server.build_server(EVERY_OPERATION).call_tool(tool, arguments)
    assert fake.calls == []
