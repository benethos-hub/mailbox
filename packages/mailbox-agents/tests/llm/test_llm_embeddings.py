"""An embedding through llm/gateway.py, the gateway mocked."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx
import pytest

from benethos_mailbox_agents.errors import (
    AnswerRefusedError,
    BudgetSpentError,
    ConfigError,
    GatewayUnavailableError,
)
from benethos_mailbox_agents.llm.gateway import Gateway


def _answer(vector: object, **more: object) -> httpx.Response:
    body = {
        "object": "list",
        "data": [{"object": "embedding", "index": 0, "embedding": vector}],
        "model": "embedder-4b",
        "usage": {"prompt_tokens": 7, "total_tokens": 7},
    }
    body.update(more)
    return httpx.Response(200, json=body)


@pytest.fixture
def answers() -> list[httpx.Response]:
    return []


@pytest.fixture
def sent() -> list[httpx.Request]:
    return []


@pytest.fixture
async def embedder(
    answers: list[httpx.Response], sent: list[httpx.Request]
) -> AsyncIterator[Gateway]:
    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answers.pop(0)

    async with Gateway(
        "https://gateway.example.test/v1/",
        "gateway-key",
        "classifier",
        timeout=120.0,
        transport=httpx.MockTransport(handle),
    ) as opened:
        yield opened


async def test_one_text_becomes_one_vector(
    answers: list[httpx.Response], embedder: Gateway, sent: list[httpx.Request]
) -> None:
    answers.append(_answer([0.25, -1, 3e-3]))

    found = await embedder.embed("embedder", "a text of a mail")

    assert found.vector == (0.25, -1.0, 0.003)
    assert (found.model, found.tokens) == ("embedder-4b", 7)
    assert found.duration_ms >= 0
    assert "0.25" not in repr(found)
    (request,) = sent
    assert request.url.path == "/v1/embeddings"
    assert request.headers["authorization"] == "Bearer gateway-key"
    assert json.loads(request.content) == {
        "model": "embedder",
        "input": "a text of a mail",
    }


async def test_the_alias_stands_in_when_no_model_is_reported(
    answers: list[httpx.Response], embedder: Gateway
) -> None:
    answers.append(_answer([1.0], model=None, usage=None))

    found = await embedder.embed("embedder", "text")

    assert (found.model, found.tokens) == ("embedder", 0)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (503, GatewayUnavailableError),
        (408, GatewayUnavailableError),
        (429, GatewayUnavailableError),
        (401, ConfigError),
        (404, ConfigError),
        (307, ConfigError),
        (400, AnswerRefusedError),
    ],
)
async def test_a_refusal_is_read_as_for_a_chat_call(
    answers: list[httpx.Response],
    embedder: Gateway,
    status: int,
    error: type[Exception],
) -> None:
    answers.append(httpx.Response(status, json={"error": {"message": "no"}}))

    with pytest.raises(error):
        await embedder.embed("embedder", "text")


async def test_a_refused_text_is_a_refused_request(
    answers: list[httpx.Response], embedder: Gateway
) -> None:
    answers.append(httpx.Response(400, json={"error": {"message": "too long"}}))

    with pytest.raises(AnswerRefusedError) as raised:
        await embedder.embed("embedder", "text")

    assert raised.value.reason == "request"


async def test_a_spent_budget_is_named(
    answers: list[httpx.Response], embedder: Gateway
) -> None:
    spent = {"error": {"type": "budget_exceeded", "code": "422"}}
    answers.append(httpx.Response(422, json=spent))

    with pytest.raises(BudgetSpentError):
        await embedder.embed("embedder", "text")


async def test_a_gateway_out_of_reach_is_unavailable() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async with Gateway(
        "https://gateway.example.test/v1",
        "gateway-key",
        "classifier",
        timeout=120.0,
        transport=httpx.MockTransport(handle),
    ) as opened:
        with pytest.raises(GatewayUnavailableError):
            await opened.embed("embedder", "text")


async def test_a_body_that_is_no_json_is_refused(
    answers: list[httpx.Response], embedder: Gateway
) -> None:
    answers.append(httpx.Response(200, text="not json"))

    with pytest.raises(AnswerRefusedError) as raised:
        await embedder.embed("embedder", "text")

    assert raised.value.reason == "schema"


@pytest.mark.parametrize(
    "body",
    [
        '{"data": [{"embedding": [0.1, NaN]}]}',
        '{"data": [{"embedding": [0.1, Infinity]}]}',
        '{"data": [{"embedding": [1' + "0" * 400 + "]}]}",
        '{"data": [{"embedding": []}]}',
        '{"data": [{"embedding": ["0.1"]}]}',
        '{"data": [{"embedding": [true]}]}',
        '{"data": [{"embedding": "0.1"}]}',
        '{"data": []}',
        '{"vector": [0.1]}',
        "[0.1]",
    ],
)
async def test_a_vector_that_is_no_list_of_finite_numbers_is_refused(
    answers: list[httpx.Response], embedder: Gateway, body: str
) -> None:
    answers.append(
        httpx.Response(200, content=body, headers={"content-type": "application/json"})
    )

    with pytest.raises(AnswerRefusedError) as raised:
        await embedder.embed("embedder", "text")

    assert raised.value.reason == "schema"
    assert "0.1" not in str(raised.value)
