"""A message handed to another agent over A2A through the gateway,
mocked: the request as sent, and what counts of the answer."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from benethos_mailbox_agents.errors import (
    BudgetSpentError,
    ConfigError,
    GatewayUnavailableError,
)
from benethos_mailbox_agents.llm.gateway import Gateway, Handed

DATA = {"account_id": "acc1", "message_id": "m1", "keywords": ["agent-invoice"]}
PARTS = [
    {"data": DATA},
    {"text": "From: a\nSubject: b\n\nc", "mediaType": "text/plain"},
]


def _gateway(handler: Callable[[httpx.Request], httpx.Response]) -> Gateway:
    return Gateway(
        "https://gateway.example.test/v1/",
        "gateway-key",
        "",
        timeout=30.0,
        transport=httpx.MockTransport(handler),
    )


def _answering(body: Any, status: int = 200) -> Callable[..., httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return handler


async def test_the_message_goes_to_the_agent_beside_the_models() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = {"messageId": "their-1", "role": "ROLE_AGENT", "parts": []}
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": {"message": answer}}
        )

    async with _gateway(handler) as gateway:
        handed = await gateway.hand_over("bookkeeper", "agents-abc", PARTS)

    assert handed == Handed(accepted=True, made="their-1")
    request = seen[0]
    assert str(request.url) == "https://gateway.example.test/a2a/bookkeeper"
    assert request.headers["Authorization"] == "Bearer gateway-key"
    assert request.headers["A2A-Version"] == "1.0"
    body = json.loads(request.content)
    assert body["method"] == "SendMessage"
    assert body["params"]["message"] == {
        "messageId": "agents-abc",
        "role": "ROLE_USER",
        "parts": PARTS,
    }


@pytest.mark.parametrize(
    ("result", "made"),
    [
        ({"task": {"id": "t-7", "status": {"state": "TASK_STATE_SUBMITTED"}}}, "t-7"),
        ({"kind": "task", "id": "t-8", "status": {"state": "completed"}}, "t-8"),
        ({"kind": "message", "messageId": "m-9", "parts": []}, "m-9"),
        ({"message": {"messageId": "with space", "parts": []}}, None),
        ({"message": {"messageId": "x" * 257, "parts": []}}, None),
        ({"message": {"parts": []}}, None),
    ],
)
async def test_an_answer_that_accepts_keeps_a_short_id(
    result: dict[str, Any], made: str | None
) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "result": result}

    async with _gateway(_answering(body)) as gateway:
        handed = await gateway.hand_over("bookkeeper", "agents-abc", PARTS)

    assert handed == Handed(accepted=True, made=made)


@pytest.mark.parametrize(
    ("body", "status", "refused"),
    [
        (
            {"jsonrpc": "2.0", "id": 1, "error": {"code": -32600, "message": "no"}},
            200,
            "error",
        ),
        (
            {
                "result": {
                    "task": {"id": "t", "status": {"state": "TASK_STATE_REJECTED"}}
                }
            },
            200,
            "rejected",
        ),
        (
            {"result": {"kind": "task", "id": "t", "status": {"state": "failed"}}},
            200,
            "rejected",
        ),
        ({"result": {"something": "else"}}, 200, "unreadable"),
        ({"result": "accepted"}, 200, "unreadable"),
        (["not", "an", "object"], 200, "unreadable"),
        ({"error": "bad request"}, 400, "status_400"),
    ],
)
async def test_an_answer_that_does_not_accept_names_a_code_of_ours(
    body: Any, status: int, refused: str
) -> None:
    async with _gateway(_answering(body, status)) as gateway:
        handed = await gateway.hand_over("bookkeeper", "agents-abc", PARTS)

    assert handed == Handed(accepted=False, refused=refused)


async def test_an_answer_that_is_no_json_does_not_accept() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>")

    async with _gateway(handler) as gateway:
        handed = await gateway.hand_over("bookkeeper", "agents-abc", PARTS)

    assert handed == Handed(accepted=False, refused="unreadable")


@pytest.mark.parametrize("status", [401, 403, 404, 302, 307])
async def test_a_fault_of_the_setup_stops_and_is_no_refusal(status: int) -> None:
    async with _gateway(_answering({"error": "no"}, status)) as gateway:
        with pytest.raises(ConfigError):
            await gateway.hand_over("bookkeeper", "agents-abc", PARTS)


@pytest.mark.parametrize("status", [500, 502, 503, 408, 429])
async def test_a_gateway_in_trouble_gives_no_answer(status: int) -> None:
    async with _gateway(_answering({}, status)) as gateway:
        with pytest.raises(GatewayUnavailableError):
            await gateway.hand_over("bookkeeper", "agents-abc", PARTS)


@pytest.mark.parametrize(
    "failure", [httpx.ConnectError("no"), httpx.ReadTimeout("slow")]
)
async def test_a_call_out_of_reach_gives_no_answer(
    failure: httpx.TransportError,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure

    async with _gateway(handler) as gateway:
        with pytest.raises(GatewayUnavailableError):
            await gateway.hand_over("bookkeeper", "agents-abc", PARTS)


async def test_a_target_is_one_part_of_the_path() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200, json={"result": {"kind": "message", "messageId": "m"}}
        )

    async with _gateway(handler) as gateway:
        await gateway.hand_over("../models", "agents-abc", PARTS)

    assert seen[0].url.raw_path == b"/a2a/..%2Fmodels"


# The refusal of a key whose budget is spent at /a2a, as LiteLLM 1.110.4
# answered it on 2026-12-04: a JSON-RPC error with the type in its data.
SPENT = {
    "jsonrpc": "2.0",
    "id": 1,
    "error": {
        "code": -32000,
        "message": "Budget has been exceeded! Key=k Current cost: 0.0",
        "data": {"type": "budget_exceeded", "param": None, "code": "422"},
    },
}

# The same from LiteLLM 1.108.34 on 2026-12-23: the type in the error.
SPENT_LTS = {
    "error": {
        "message": "Budget has been exceeded! Key=k Current cost: 0.0",
        "type": "budget_exceeded",
        "param": None,
        "code": "422",
    }
}


@pytest.mark.parametrize("spent", [SPENT, SPENT_LTS], ids=["1.110.4", "1.108.34"])
async def test_a_spent_budget_is_no_answer_and_no_refusal(
    spent: dict[str, Any],
) -> None:
    async with _gateway(_answering(spent, status=422)) as gateway:
        with pytest.raises(BudgetSpentError):
            await gateway.hand_over("bookkeeper", "agents-abc", PARTS)


async def test_another_422_of_an_agent_stays_a_refusal() -> None:
    other = {**SPENT, "error": {**SPENT["error"], "data": {"type": "other"}}}

    async with _gateway(_answering(other, status=422)) as gateway:
        handed = await gateway.hand_over("bookkeeper", "agents-abc", PARTS)

    assert handed == Handed(accepted=False, refused="status_422")
