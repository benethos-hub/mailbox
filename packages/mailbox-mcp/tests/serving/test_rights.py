"""The tools follow the token's rights while the server runs: a right
granted adds its tool, one taken away removes it, and the client is
told. A refused token is asked for no more."""

from __future__ import annotations

import logging

import anyio
import pytest

from benethos_mailbox_mcp.serving import listeners as listeners_serving
from benethos_mailbox_mcp.serving import rights as rights_serving

from ..rights_helpers import (
    ME,
    READ,
    Service,
    connected,
    following,
    me_with,
    until,
)

SHARE = "share_attachment"
# The source of the lines of the rights: their module.
LOG = rights_serving.logger.name


async def test_a_granted_right_adds_its_tool() -> None:
    service = Service(ME)
    async with connected(following(service, READ)) as client:
        assert SHARE not in await client.tools()
        service.me = me_with(SHARE)
        await client.told()
        assert SHARE in await client.tools()


async def test_a_right_taken_away_removes_its_tool() -> None:
    service = Service(me_with(SHARE))
    async with connected(following(service, [*READ, SHARE])) as client:
        assert SHARE in await client.tools()
        service.me = ME
        await client.told()
        assert SHARE not in await client.tools()


async def test_the_tools_keep_their_order() -> None:
    """A tool granted later stands where it would have at start."""
    service = Service(ME)
    async with connected(following(service, READ)) as client:
        service.me = me_with(SHARE)
        await client.told()
        later = await client.tools()
    async with connected(following(Service(ME), [*READ, SHARE], every=0)) as client:
        assert later == await client.tools()


async def test_nothing_changed_tells_nobody() -> None:
    service = Service(ME)
    async with connected(following(service, READ)) as client:
        await until(lambda: service.asked >= 3)
        assert client.received == []


async def test_the_change_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    service = Service(ME)
    with caplog.at_level(logging.INFO, logger=LOG):
        async with connected(following(service, READ)) as client:
            await client.tools()
            service.me = me_with(SHARE)
            await client.told()
    assert f"tools changed, 1 client told: +{SHARE}" in caplog.text


async def test_a_refused_token_removes_every_tool_and_asks_no_more(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A refusal counts against this address like a wrong token, and ten
    lock it, the UI's sign-in included."""
    service = Service(ME)
    with caplog.at_level(logging.WARNING, logger=LOG):
        async with connected(following(service, READ)) as client:
            service.status = 401
            await client.told()
            assert await client.tools() == ["server_status"]
            asked = service.asked
            await anyio.sleep(0.1)
            assert service.asked == asked
    assert "refused the token (HTTP 401)" in caplog.text


async def test_a_403_to_me_takes_the_tools_until_it_passes() -> None:
    service = Service(ME)
    async with connected(following(service, READ)) as client:
        service.status = 403
        await client.told()
        assert await client.tools() == ["server_status"]
        service.status = 200
        await client.told(2)
        assert "list_accounts" in await client.tools()


async def test_a_service_that_does_not_answer_leaves_the_tools(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Warned once per outage, not on every try."""
    service = Service(ME)
    with caplog.at_level(logging.INFO, logger=LOG):
        async with connected(following(service, READ)) as client:
            before = await client.tools()
            service.down = True
            asked = service.asked
            await until(lambda: service.asked >= asked + 3)
            assert await client.tools() == before
            service.down = False
            await until(lambda: "answers again" in caplog.text)
            assert client.received == []
    assert caplog.text.count("could not ask what the token may do") == 1


async def test_an_answer_that_cannot_be_decoded_leaves_the_tools() -> None:
    """It ends neither the asking nor the server."""
    service = Service(ME)
    async with connected(following(service, READ)) as client:
        before = await client.tools()
        service.garbled = True
        asked = service.asked
        await until(lambda: service.asked >= asked + 3)
        assert await client.tools() == before


async def test_without_an_interval_it_asks_only_at_start() -> None:
    """A tool refused for a missing right asks nothing either."""
    service = Service(ME)
    async with connected(following(service, READ, every=0)) as client:
        await client.tools()
        await client.session.call_tool(
            "get_message", {"account_id": "acc_1", "message_id": "msg_1"}
        )
        await anyio.sleep(0.05)
    assert service.asked == 0


# --- a tool's error ---------------------------------------------------------------

MESSAGE = {"account_id": "acc_1", "message_id": "msg_1"}
# An interval no test waits for: what is asked comes from the tool.
LONG = 3600


async def test_a_tool_refused_for_a_missing_right_asks_at_once() -> None:
    """The right may have been taken away a moment ago: the next tick
    would be up to a minute away."""
    service = Service(me_with(SHARE))
    async with connected(following(service, [*READ, SHARE], every=LONG)) as client:
        service.me = ME
        refused = await client.session.call_tool("get_message", MESSAGE)
        assert refused.is_error
        await client.told()
        assert service.asked == 1
        assert SHARE not in await client.tools()


async def test_a_refused_token_on_a_tool_takes_every_tool() -> None:
    """The model would try again, and each try counts against the
    address. The token is not asked for again either."""
    service = Service(ME)
    service.refusal = (401, "unauthorized")
    async with connected(following(service, READ)) as client:
        await client.session.call_tool("get_message", MESSAGE)
        await client.told()
        assert await client.tools() == ["server_status"]
        asked = service.asked
        await anyio.sleep(0.1)
        assert service.asked == asked


@pytest.mark.parametrize(
    "refusal",
    [(403, "recipient_not_allowed"), (404, "not_found"), (502, "provider_error")],
)
async def test_other_refusals_ask_nothing(refusal: tuple[int, str]) -> None:
    """A grant's limit, an unknown message or a mail server: no right
    is missing."""
    service = Service(ME)
    service.refusal = refusal
    async with connected(following(service, READ, every=LONG)) as client:
        await client.session.call_tool("get_message", MESSAGE)
        assert service.asked == 0
        assert client.received == []


async def test_refusals_in_a_row_ask_once() -> None:
    service = Service(ME)
    async with connected(following(service, READ, every=LONG)) as client:
        for _ in range(3):
            await client.session.call_tool("get_message", MESSAGE)
        assert service.asked == 1


async def test_a_tool_taken_away_answers_the_right_it_misses(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A client that calls the tool before it lists anew learns why, not
    "Unknown tool". The log names the tool and none of the arguments."""
    service = Service(me_with(SHARE))
    with caplog.at_level(logging.WARNING, logger=listeners_serving.logger.name):
        async with connected(following(service, [*READ, SHARE])) as client:
            service.me = ME
            await client.told()
            arguments = {"account_id": "acc_1", "message_id": "m-secret"}
            result = await client.session.call_tool(SHARE, arguments)
    said = result.content[0].text  # type: ignore[union-attr]
    assert result.is_error
    assert said.startswith(f"{SHARE} is not offered to this token now: ")
    assert "it needs share in the can of an account" in said
    assert "reconnect the client" in said
    assert f"a call of {SHARE}, which this token is not offered now" in caplog.text
    assert "m-secret" not in caplog.text


async def test_a_hidden_tool_with_wrong_arguments_is_not_offered() -> None:
    """Every tool is registered, the hidden ones as well: a call of one
    whose arguments its schema refuses still learns that it is not
    offered, and reaches no service."""
    service = Service(ME)
    async with connected(following(service, READ, every=0)) as client:
        assert SHARE not in await client.tools()
        result = await client.session.call_tool(SHARE, {"account_id": 7})
    said = result.content[0].text  # type: ignore[union-attr]
    assert result.is_error
    assert said.startswith(f"{SHARE} is not offered to this token now: ")
    assert "/v1/accounts/7" not in " ".join(service.paths)


async def test_a_name_the_server_does_not_know_stays_unknown() -> None:
    async with connected(following(Service(ME), READ)) as client:
        result = await client.session.call_tool("no_such_tool", {})
    assert result.is_error
    assert "Unknown tool" in result.content[0].text  # type: ignore[union-attr]


async def test_after_a_refused_token_a_call_says_so() -> None:
    service = Service(ME)
    async with connected(following(service, READ)) as client:
        service.status = 401
        await client.told()
        result = await client.session.call_tool("list_accounts", {})
    said = result.content[0].text  # type: ignore[union-attr]
    assert "the service refused this server's token" in said
    assert "A new token needs a restart of the server" in said
