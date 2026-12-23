"""server_status: the core from memory, without a request, the same shape
both ways, offered whatever the token may do."""

from __future__ import annotations

import re
import sys
from importlib.metadata import version

import anyio
import httpx
import pytest

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_mcp import __version__
from benethos_mailbox_mcp.errors import ApiError, ServiceUnavailableError
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.tools import Running, Seen, status

from ..rights_helpers import (
    ME,
    READ,
    Connected,
    Service,
    connected,
    following,
    until,
)

CORE = ["name", "version", "transport", "python", "mcp", "uptime_seconds"]
UPSTREAM = [
    "reachable",
    "checked_seconds_ago",
    "token_set",
    "service_version",
    "versions_match",
    "token_valid",
    "available",
    "tools_offered",
]


async def answer_of(client: Connected, details: bool | None = None) -> str:
    arguments = {} if details is None else {"details": details}
    result = await client.session.call_tool("server_status", arguments)
    assert not result.is_error
    assert result.structured_content is None
    return "".join(getattr(part, "text", "") for part in result.content)


def fields(text: str) -> dict[str, str]:
    """Each ``key: value`` line, its indent kept in the key."""
    found = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        found[key] = value.strip()
    return found


async def test_the_core_by_name_and_order_without_a_request() -> None:
    service = Service(ME)
    async with connected(following(service, READ, every=0)) as client:
        asked = service.asked
        text = await answer_of(client)
    assert service.asked == asked
    assert list(fields(text)) == CORE
    python = sys.version_info
    assert fields(text) == {
        "name": "benethos-mailbox-mcp",
        "version": __version__,
        "transport": "stdio",
        "python": f"{python.major}.{python.minor}.{python.micro}",
        "mcp": version("mcp"),
        "uptime_seconds": fields(text)["uptime_seconds"],
    }
    assert re.fullmatch(r"\d+", fields(text)["uptime_seconds"])


async def test_details_add_the_upstream_block_and_ask_no_one() -> None:
    """Passive: what the server's own requests showed, nothing asked for
    the answer."""
    service = Service(ME)
    async with connected(following(service, READ, every=0)) as client:
        await until(lambda: "/v1/health" in service.paths)
        asked = len(service.paths)
        text = await answer_of(client, details=True)
        assert await answer_of(client, details=False) == await answer_of(client)
        assert len(service.paths) == asked
    lines = text.splitlines()
    assert [line.split(":")[0] for line in lines[: len(CORE)]] == CORE
    assert lines[len(CORE) : len(CORE) + 2] == ["details:", "  upstream:"]
    below = lines[len(CORE) + 2 :]
    assert [line.partition(":")[0] for line in below] == [
        f"    {key}" for key in UPSTREAM
    ]


async def test_the_tools_offered_are_the_tools_listed() -> None:
    """server_status among them, in the order the client is listed them."""
    async with connected(following(Service(ME), READ, every=0)) as client:
        offered = fields(await answer_of(client, details=True))["    tools_offered"]
        tools = await client.tools()
    assert "server_status" in tools
    assert offered.split(", ") == tools


async def test_it_is_offered_without_any_right() -> None:
    tools = await server.build_server([]).list_tools()
    assert [tool.name for tool in tools] == ["list_accounts", "server_status"]
    [found] = [tool for tool in tools if tool.name == "server_status"]
    assert list(found.input_schema["properties"]) == ["details"]
    assert found.input_schema["properties"]["details"]["default"] is False
    assert len((found.description or "").split(". ")) == 2


def test_the_answer_of_a_server_that_saw_nothing() -> None:
    running = Running("streamable-http", started=100.0)
    text = status.answer(running, True, now=142.9)
    found = {key.strip(): value for key, value in fields(text).items()}
    assert (found["transport"], found["uptime_seconds"]) == ("streamable-http", "42")
    assert {key: found[key] for key in UPSTREAM} == {
        "reachable": "unknown",
        "checked_seconds_ago": "never",
        "token_set": "no",
        "service_version": "unknown",
        "versions_match": "unknown",
        "token_valid": "unknown",
        "available": "unknown",
        "tools_offered": "none",
    }


async def test_outside_a_server_it_answers_all_the_same() -> None:
    result = await status.server_status(details=True)
    text = "".join(getattr(part, "text", "") for part in result.content)
    assert fields(text)["transport"] == "unknown"


@pytest.mark.parametrize("details", [False, True])
async def test_no_part_of_the_token_shows(details: bool) -> None:
    secret = "tok_" + "9f3c1a7e5b2d4f60" * 2
    service = Service(ME)

    def connect() -> MailboxClient:
        return MailboxClient(
            "https://mail.test", secret, transport=httpx.MockTransport(service)
        )

    async with connected(server.build_server(READ, connect)) as client:
        text = await answer_of(client, details)
    windows = {secret[n : n + 6] for n in range(len(secret) - 5)}
    assert not any(window in text for window in windows)


# --- the service as the server saw it ----------------------------------------------

MESSAGE = {"account_id": "acc_1", "message_id": "m1"}


def upstream(text: str) -> dict[str, str]:
    return {key.strip(): value for key, value in fields(text).items()}


async def settled(client: Connected, key: str, value: str) -> dict[str, str]:
    """The upstream block once ``key`` reads ``value``: the server learns
    beside the call, never for it."""
    with anyio.fail_after(3):
        while (found := upstream(await answer_of(client, True)))[key] != value:
            await anyio.sleep(0.005)
    return found


async def test_a_service_of_the_same_version_that_took_the_token() -> None:
    service = Service(ME)
    service.version = __version__
    async with connected(following(service, READ)) as client:
        await until(lambda: service.asked >= 1)
        found = await settled(client, "token_valid", "yes")
    assert found["reachable"] == "yes"
    assert found["service_version"] == __version__
    assert found["versions_match"] == "yes"
    assert re.fullmatch(r"\d+", found["checked_seconds_ago"])


async def test_a_service_of_another_version() -> None:
    service = Service(ME)
    service.version = "0.0.1"
    async with connected(following(service, READ, every=0)) as client:
        found = await settled(client, "service_version", "0.0.1")
    assert found["versions_match"] == "no"


async def test_a_service_that_does_not_answer() -> None:
    """The tool does not fail when the service does not answer."""
    service = Service(ME)
    service.version, service.down = __version__, True
    async with connected(following(service, READ, every=0)) as client:
        found = await settled(client, "reachable", "no")
    assert found["checked_seconds_ago"] != "never"
    assert found["service_version"] == "unknown"


async def test_a_refused_token() -> None:
    """A refused token takes every other tool away and leaves this one,
    which says why."""
    service = Service(ME)
    service.version = __version__
    async with connected(following(service, READ)) as client:
        service.status = 401
        await client.told()
        found = await settled(client, "token_valid", "no")
        assert await client.tools() == ["server_status"]
    assert found["reachable"] == "yes"
    assert found["tools_offered"] == "server_status"


async def test_a_token_refused_at_the_start_leaves_the_version_unknown() -> None:
    """The version comes from ``/v1/health``, which names it to a valid
    token alone."""
    service = Service(ME)
    service.version, service.status = __version__, 401
    async with connected(following(service, READ, every=0)) as client:
        found = await settled(client, "token_valid", "no")
    assert "/v1/health" in service.paths
    assert found["service_version"] == "unknown"
    assert found["versions_match"] == "unknown"


async def test_a_token_refused_on_a_tool_leaves_the_version_unknown() -> None:
    """A tool's call that the service refuses the token for takes the
    version seen before: a service that does not take the token names
    none."""
    service = Service(ME)
    service.version = __version__
    async with connected(following(service, READ, every=0)) as client:
        await settled(client, "service_version", __version__)
        service.status = 401
        await client.session.call_tool("list_accounts", {})
        found = await settled(client, "token_valid", "no")
    assert found["service_version"] == "unknown"
    assert found["versions_match"] == "unknown"


async def test_a_service_without_the_health_under_v1_names_no_version() -> None:
    """A service before ``/v1/health`` answers it with 404: reachable,
    its version unknown."""
    service = Service(ME)
    service.refusal = (404, "not_found")
    async with connected(following(service, READ, every=0)) as client:
        await until(lambda: "/v1/health" in service.paths)
        found = await settled(client, "reachable", "yes")
    assert found["service_version"] == "unknown"
    assert found["versions_match"] == "unknown"


async def test_a_tool_call_tells_what_it_found() -> None:
    service = Service(ME)
    service.refusal = (401, "unauthorized")
    async with connected(following(service, READ, every=0)) as client:
        await client.session.call_tool("get_message", MESSAGE)
        found = await settled(client, "token_valid", "no")
    assert found["reachable"] == "yes"


async def test_a_tool_call_to_a_service_that_is_gone() -> None:
    service = Service(ME)
    async with connected(following(service, READ, every=0)) as client:
        before = await settled(client, "reachable", "yes")
        service.down = True
        await client.session.call_tool("list_accounts", {})
        found = await settled(client, "reachable", "no")
    # A service that is gone tells nothing new of the token.
    assert found["token_valid"] == before["token_valid"]


def test_the_start_saw_the_service_take_the_token() -> None:
    seen = status.seen_at_start(token_set=True)
    assert (seen.token_set, seen.reachable, seen.token_valid) == (
        True,
        "yes",
        "yes",
    )
    assert seen.checked is not None


@pytest.mark.parametrize(
    "error",
    [
        ApiError(502, "unexpected_response", "Bad Gateway"),
        ApiError(504, "unexpected_response", "Gateway Timeout"),
        ApiError(502, "unexpected_response", "the answer could not be read"),
    ],
)
def test_a_gateway_in_front_of_the_service_tells_nothing_of_it(
    error: ApiError,
) -> None:
    """Caddy in front of a stopped service, or an answer the client could
    not read: what was seen stands (review 2026-11-17, finding 9)."""
    before = Running(seen=Seen(reachable="no", token_valid="no"))
    seen = status.saw(before, error).seen
    assert (seen.reachable, seen.token_valid) == ("no", "no")


def test_a_failure_of_a_provider_is_the_service_answering() -> None:
    """The service's own 502, with its code, came from a service that
    took the token."""
    error = ApiError(502, "provider_error", "the mail server failed")
    seen = status.saw(Running(seen=Seen(token_valid="no")), error).seen
    assert (seen.reachable, seen.token_valid) == ("yes", "yes")


def test_a_service_without_its_database_answers_but_cannot_work() -> None:
    """Every route of the service, ``/health`` too, answers 503 with
    ``service_unavailable`` while its database is away: reachable, not
    available, and the token as unknown as before."""
    away = ApiError(503, "service_unavailable", "the service cannot work now")
    seen = status.saw(Running(), away).seen
    assert (seen.reachable, seen.available, seen.token_valid) == (
        "yes",
        "no",
        "unknown",
    )
    seen = status.saw(Running(seen=seen)).seen
    assert (seen.reachable, seen.available, seen.token_valid) == ("yes", "yes", "yes")


@pytest.mark.parametrize("known", ["yes", "no", "unknown"])
@pytest.mark.parametrize(
    "error",
    [
        ApiError(502, "connect_error", "the authorization server failed"),
        ApiError(503, "service_unavailable", "the service cannot work now"),
    ],
)
def test_an_authorization_server_away_tells_nothing_of_the_token(
    error: ApiError, known: str
) -> None:
    """The service asks it about the token of a connected app: it
    answered before it knew whether to take the token."""
    seen = status.saw(Running(seen=Seen(token_valid=known)), error).seen
    assert (seen.reachable, seen.available) == ("yes", "no")
    assert seen.token_valid == known


@pytest.mark.parametrize(
    "error",
    [
        ApiError(429, "rate_limited", "too many requests"),
        ApiError(503, "setup_required", "no user exists yet"),
        ApiError(403, "forbidden", "not allowed"),
    ],
)
def test_other_refusals_leave_the_service_available(error: ApiError) -> None:
    seen = status.saw(Running(), error).seen
    assert (seen.reachable, seen.available) == ("yes", "yes")


def test_a_service_that_does_not_answer_is_of_unknown_availability() -> None:
    before = Running(seen=Seen(reachable="yes", available="no"))
    seen = status.saw(before, ServiceUnavailableError("down")).seen
    assert (seen.reachable, seen.available) == ("no", "unknown")
