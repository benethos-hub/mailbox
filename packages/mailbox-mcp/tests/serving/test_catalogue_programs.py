"""The catalogue in every program: each lists its own tools and runs
none but server_status, asks no service and sends no request, and heeds
none of its other settings but those of serving."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import anyio
import httpx
import pytest
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from mcp.server.mcpserver.exceptions import ToolError

from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.programs.passthrough import start as passthrough_start
from benethos_mailbox_mcp.serving import CATALOGUE, CATALOGUE_PER_CALLER, guards, server
from benethos_mailbox_mcp.serving import http as http_serving

from ..repository_helpers import ROOT
from .http_helpers import serving

DOCS = ROOT / "docs" / "mailbox-mcp"
RECORDS = {
    program: DOCS / f"mcp-tools-{program}.json"
    for program in ("token", "passthrough", "oauth")
}
SAID = {
    "token": CATALOGUE,
    "passthrough": CATALOGUE_PER_CALLER,
    "oauth": CATALOGUE_PER_CALLER,
}
SERVICE_TOKEN = "a-token-of-the-service"  # pragma: allowlist secret


@pytest.fixture
def no_service(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """Every request a client sends over the network, each refused, and
    every way a start asks the service, each failing the test."""
    sent: list[httpx.Request] = []

    async def refuse(_: Any, request: httpx.Request) -> httpx.Response:
        sent.append(request)
        raise httpx.ConnectError("no service for a catalogue", request=request)

    async def asked(*_: Any) -> Any:
        raise AssertionError("a catalogue asks the service nothing")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)
    monkeypatch.setattr(server, "allowed_operations", asked)
    monkeypatch.setattr(passthrough_start, "check", asked)
    return sent


def _started(
    monkeypatch: pytest.MonkeyPatch, program: str, **variables: str
) -> tuple[Any, dict[str, Any]]:
    """The server ``program`` serves as a catalogue, and how it serves."""
    found: list[tuple[Any, dict[str, Any]]] = []
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", "true")
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(
        cli.serving,
        "serve_http",
        lambda built, settings, **kwargs: found.append(
            (built, {**dict(settings), **kwargs})
        ),
    )
    monkeypatch.setattr(
        cli.serving,
        "serve_stdio",
        lambda built, token: found.append((built, {"token": token})),
    )
    cli.main([] if program == "token" else [program])
    [started] = found
    return started


async def _listed(built: Any) -> list[dict[str, Any]]:
    return [
        tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        for tool in await built.list_tools()
    ]


@pytest.mark.parametrize("program", ["token", "passthrough", "oauth"])
def test_each_program_lists_its_own_tools_and_runs_none(
    monkeypatch: pytest.MonkeyPatch, no_service: list[httpx.Request], program: str
) -> None:
    # A service the client would refuse: not heeded.
    built, _ = _started(
        monkeypatch,
        program,
        MAILBOX_SERVICE_URL="http://mail.example.org:8080",
    )
    listed = anyio.run(_listed, built)
    assert listed == json.loads(RECORDS[program].read_text(encoding="utf-8"))
    status = anyio.run(built.call_tool, "server_status", {"details": True})
    assert "token_set: no" in json.dumps(status, default=str)
    with pytest.raises(ToolError, match=re.escape(SAID[program])):
        anyio.run(built.call_tool, "list_folders", {"account_id": "acc_1"})
    assert no_service == []


@pytest.mark.parametrize(
    "addresses",
    [
        {},
        {
            "MAILBOX_MCP_PUBLIC_URL": "https://mcp.example.org/mcp",
            "MAILBOX_MCP_AUTHORIZATION_SERVER": "https://auth.example.org",
        },
        # Set but broken: not heeded either.
        {"MAILBOX_MCP_PUBLIC_URL": "http://mcp.example.org/mcp?a=1"},
    ],
)
def test_oauth_starts_as_a_catalogue_whatever_its_two_addresses(
    monkeypatch: pytest.MonkeyPatch,
    no_service: list[httpx.Request],
    addresses: dict[str, str],
) -> None:
    _, how = _started(monkeypatch, "oauth", **addresses)
    assert (how["callers"], how["protected"], how["token"]) == (None, None, None)
    assert how["catalogue"] is True
    assert no_service == []


@pytest.mark.parametrize(
    ("program", "variables"),
    [
        ("token", {"MAILBOX_SERVICE_TOKEN_FILE": "no-such-file"}),
        ("token", {"MAILBOX_MCP_ATTACH_DIRS": "no-such-folder"}),
        ("token", {"MAILBOX_MCP_ATTACH_URLS": "http://files.example.org/"}),
        ("token", {"MAILBOX_MCP_RIGHTS_SECONDS": "-1"}),
        ("passthrough", {"MAILBOX_MCP_RIGHTS_SECONDS": "0"}),
        ("passthrough", {"MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER": "0"}),
        ("oauth", {"MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE": "none"}),
    ],
)
def test_a_catalogue_stops_for_no_setting_it_does_not_heed(
    monkeypatch: pytest.MonkeyPatch,
    no_service: list[httpx.Request],
    program: str,
    variables: dict[str, str],
) -> None:
    _started(monkeypatch, program, **variables)
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", "false")
    with pytest.raises(SystemExit):
        cli.main([program])
    assert no_service == []


@pytest.mark.parametrize("catalogue", ["true", "false"])
def test_a_wrong_file_of_the_guards_token_stops_a_catalogue_too(
    monkeypatch: pytest.MonkeyPatch, catalogue: str
) -> None:
    """It still guards a catalogue over HTTP."""
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", catalogue)
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN_FILE", "no-such-file")
    with pytest.raises(SystemExit):
        cli.main([])


def test_the_token_program_starts_beside_a_service_token_and_sends_it_never(
    monkeypatch: pytest.MonkeyPatch, no_service: list[httpx.Request]
) -> None:
    built, _ = _started(monkeypatch, "token", MAILBOX_SERVICE_TOKEN=SERVICE_TOKEN)
    anyio.run(built.call_tool, "server_status", {})
    with pytest.raises(ToolError):
        anyio.run(built.call_tool, "list_folders", {"account_id": "acc_1"})
    assert no_service == []


def test_a_catalogue_per_caller_serves_a_client_without_a_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built, how = _started(monkeypatch, "passthrough")
    app = http_serving.http_app(
        built,
        path="/mcp",
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=how["token"],
        callers=how["callers"],
    )

    async def listed(url: str) -> list[str]:
        http = create_mcp_http_client()
        async with http, Client(streamable_http_client(url, http_client=http)) as c:
            await c.call_tool("server_status", {})
            return [tool.name for tool in (await c.list_tools()).tools]

    with serving(app) as url:
        names = anyio.run(listed, url)
    assert len(names) == len(json.loads(RECORDS["passthrough"].read_text("utf-8")))


@pytest.mark.parametrize("program", ["passthrough", "oauth"])
def test_a_setting_of_another_program_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, program: str
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", "true")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", SERVICE_TOKEN)
    with pytest.raises(SystemExit) as caught:
        cli.main([program])
    said = str(caught.value)
    assert "MAILBOX_SERVICE_TOKEN is a setting of the token program" in said
    assert SERVICE_TOKEN not in said


def test_origins_that_name_no_host_still_refuse_a_catalogue_per_caller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", "true")
    monkeypatch.setenv("MAILBOX_MCP_ALLOWED_ORIGINS", "*://mcp.example.org")
    with pytest.raises(SystemExit, match="set MAILBOX_MCP_ALLOWED_HOSTS"):
        cli.main(["passthrough"])


@pytest.mark.parametrize("program", ["token", "passthrough", "oauth"])
def test_a_catalogue_over_http_warns_of_no_token(
    monkeypatch: pytest.MonkeyPatch,
    no_service: list[httpx.Request],
    caplog: pytest.LogCaptureFixture,
    program: str,
) -> None:
    """It runs no tool, and two of the programs refuse the setting."""
    monkeypatch.setenv("MAILBOX_MCP_CATALOGUE", "true")
    monkeypatch.setattr(http_serving, "run_http", lambda *_, **__: None)
    arguments = ["--transport", "streamable-http"] if program == "token" else [program]
    with caplog.at_level(logging.INFO):
        cli.main(arguments)
    assert "MAILBOX_MCP_BEARER_TOKEN" not in caplog.text
    assert "this server's user" not in caplog.text
    assert "A catalogue: whoever reaches it lists the tools" in caplog.text
