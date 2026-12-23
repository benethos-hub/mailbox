"""A server whose callers each bring their own token, with a real client
per caller over HTTP: each lists its own tools, and each call reaches the
service with its caller's token."""

from __future__ import annotations

import logging
from typing import Any

import anyio
import pytest

from benethos_mailbox_common.values import secret
from benethos_mailbox_mcp.callers.store import IDLE
from benethos_mailbox_mcp.errors import (
    AWAY_FOR_A_CALLER,
    MAY_BE_DONE_FOR_A_CALLER,
    ServiceTimeoutError,
    ServiceUnavailableError,
    for_the_model,
)

from ..callers_helpers import (
    ALICE,
    BOB,
    FOLDERS,
    SHARE,
    Service,
    app_of,
    connected,
    listening,
    names,
)
from ..clocks import Seconds
from ..rights_helpers import LIST_CHANGED, ME, me_with
from .http_helpers import serving


@pytest.fixture
def alice_and_bob() -> Service:
    """Alice reads, Bob may do nothing on any account."""
    found = Service()
    found.answers[BOB] = (200, {**ME, "user_id": "usr_bob", "accounts": []})
    found.routes[FOLDERS] = [
        {"id": "f1", "name": "Inbox", "role": "inbox", "unread": 2, "total": 5}
    ]
    return found


async def test_each_caller_lists_and_calls_as_itself(alice_and_bob: Service) -> None:
    with serving(app_of(alice_and_bob)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            assert "list_folders" in await names(alice)
            assert "list_folders" not in await names(bob)
            assert "server_status" in await names(bob)

            mine = await alice.call_tool("list_folders", {"account_id": "acc_1"})
            assert not mine.is_error
            theirs = await bob.call_tool("list_folders", {"account_id": "acc_1"})
            assert theirs.is_error
            said = "".join(getattr(part, "text", "") for part in theirs.content)
            assert said.startswith("list_folders is not offered to this token now")
            await bob.call_tool("list_accounts", {})
    reached = [(token, path) for token, path in alice_and_bob.calls if path == FOLDERS]
    assert reached == [(ALICE, FOLDERS)]
    # list_accounts reads /v1/me: once more for Bob, with Bob's token.
    assert alice_and_bob.calls.count((BOB, "/v1/me")) == 2
    assert alice_and_bob.calls.count((ALICE, "/v1/me")) == 1


async def test_a_caller_whose_rights_grew_is_told_alone(
    alice_and_bob: Service, caplog: pytest.LogCaptureFixture
) -> None:
    """After the interval a caller's next request asks again. Its own
    connection learns that its list changed, another caller's does not:
    the server tells one client."""
    received: dict[str, list[str]] = {ALICE: [], BOB: []}
    told = anyio.Event()
    clock = Seconds()

    with (
        caplog.at_level(logging.INFO),
        serving(app_of(alice_and_bob, clock=clock)) as url,
    ):
        async with (
            listening(url, ALICE, received, told) as alice,
            listening(url, BOB, received) as bob,
        ):
            assert SHARE not in await names(alice)
            await names(bob)
            alice_and_bob.answers[ALICE] = (
                200,
                {**me_with(SHARE), "user_id": "usr_alice"},
            )
            clock.now += 60
            assert SHARE in await names(alice)
            with anyio.fail_after(3):
                await told.wait()
            await names(bob)
    assert LIST_CHANGED not in received[BOB]
    changed = [
        r.getMessage() for r in caplog.records if "tools changed" in r.getMessage()
    ]
    assert len(changed) == 1
    assert "usr_alice, 1 client told" in changed[0]


async def test_a_caller_that_only_listens_keeps_its_session(
    alice_and_bob: Service,
) -> None:
    """Its stream is open for longer than an idle caller is kept, and
    another caller comes in."""
    clock = Seconds()
    received: dict[str, list[str]] = {ALICE: []}
    with serving(app_of(alice_and_bob, clock=clock)) as url:
        async with listening(url, ALICE, received) as alice:
            assert "list_folders" in await names(alice)
            clock.now += IDLE + 1
            async with connected(url, BOB) as bob:
                assert "server_status" in await names(bob)
            assert "list_folders" in await names(alice)


async def test_server_status_tells_each_caller_its_tools(
    alice_and_bob: Service,
) -> None:
    with serving(app_of(alice_and_bob)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            told, listed = {}, {}
            for name, client in (("alice", alice), ("bob", bob)):
                listed[name] = await names(client)
                result = await client.call_tool("server_status", {"details": True})
                text = "".join(getattr(part, "text", "") for part in result.content)
                told[name] = dict(
                    line.strip().split(": ", 1)
                    for line in text.splitlines()
                    if ": " in line
                )
    assert "list_folders" in told["alice"]["tools_offered"]
    assert "list_folders" not in told["bob"]["tools_offered"]
    for name, each in told.items():
        assert each["tools_offered"].split(", ") == listed[name]
        assert each["token_set"] == "yes"
        assert each["token_valid"] == "yes"
        assert each["reachable"] == "yes"
        assert each["service_version"] == "0.0.0"


async def test_a_token_refused_leaves_the_version_for_the_others(
    alice_and_bob: Service,
) -> None:
    with serving(app_of(alice_and_bob)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            await names(alice)
            await names(bob)
            del alice_and_bob.answers[ALICE]
            await alice.call_tool("list_folders", {"account_id": "acc_1"})
            told = await _status(bob)
    assert told["token_valid"] == "yes"
    assert told["service_version"] == "0.0.0"


async def test_a_service_away_is_told_without_its_address(
    alice_and_bob: Service,
) -> None:
    with serving(app_of(alice_and_bob)) as url:
        async with connected(url, ALICE) as alice:
            await names(alice)
            alice_and_bob.away = True
            result = await alice.call_tool("list_folders", {"account_id": "acc_1"})
    text = "".join(getattr(part, "text", "") for part in result.content)
    assert result.is_error
    assert text.endswith(AWAY_FOR_A_CALLER)
    assert "mail.test" not in text


async def test_a_caller_the_service_does_not_tell_is_not_told_to_restart(
    alice_and_bob: Service,
) -> None:
    alice_and_bob.answers[BOB] = (
        403,
        {"error": {"code": "forbidden", "message": "no"}},
    )
    with serving(app_of(alice_and_bob)) as url:
        async with connected(url, BOB) as bob:
            assert await names(bob) == ["server_status"]
            result = await bob.call_tool("list_accounts", {})
    text = "".join(getattr(part, "text", "") for part in result.content)
    assert result.is_error
    assert "does not let this token ask what it may do" in text
    assert "restart of the server" not in text


async def _status(client: Any) -> dict[str, str]:
    result = await client.call_tool("server_status", {"details": True})
    text = "".join(getattr(part, "text", "") for part in result.content)
    return dict(
        line.strip().split(": ", 1) for line in text.splitlines() if ": " in line
    )


async def test_the_log_names_the_user_and_never_the_token(
    alice_and_bob: Service, caplog: pytest.LogCaptureFixture
) -> None:
    """Through the door, the list, a call of a tool not offered and one
    that fails, at DEBUG: lines name the caller's user, none the token or
    its digest. A refused token has no user, and its line says no more."""
    with caplog.at_level(logging.DEBUG), serving(app_of(alice_and_bob)) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            await names(alice)
            await alice.call_tool(
                "get_message", {"account_id": "acc_1", "message_id": "m1"}
            )
            await bob.call_tool("list_folders", {"account_id": "acc_1"})
        # The client's 401, inside the groups of its task groups.
        with pytest.raises(ExceptionGroup):
            async with connected(url, "a-wrong-token") as stranger:
                await names(stranger)
    for token in (ALICE, BOB, "a-wrong-token"):
        assert token not in caplog.text
        assert secret.digest(token) not in caplog.text
    lines = [record.getMessage() for record in caplog.records]
    assert any(
        line.startswith("tool get_message failed for user usr_alice: ")
        for line in lines
    )
    assert (
        "a call of list_folders for user usr_bob, which this token is not offered now"
        in lines
    )
    assert "the service refused a token (HTTP 401)" in lines


def test_a_caller_is_told_that_a_slow_send_may_have_gone_out() -> None:
    slow = ServiceTimeoutError("no answer", may_be_done=True)
    assert str(for_the_model(slow, per_caller=True)) == MAY_BE_DONE_FOR_A_CALLER
    assert "the same arguments" in MAY_BE_DONE_FOR_A_CALLER
    broken = ServiceUnavailableError("https://intern.example", may_be_done=True)
    assert str(for_the_model(broken, per_caller=True)) == MAY_BE_DONE_FOR_A_CALLER
    read = ServiceTimeoutError("no answer")
    assert str(for_the_model(read, per_caller=True)) == AWAY_FOR_A_CALLER
