"""The model gateway: the only module that talks to it.

One call is one chat completion of two messages, the agent's system prompt
and the content of a mail, with the answer forced into a JSON schema by
``response_format`` and validated again with pydantic. No tools are sent,
no conversation is kept, no model SDK is used. No sampling setting is
sent either: some models refuse one, so the gateway sets it per model.
What the gateway reports as its model is returned with the answer, with
the tokens and the duration. An embedding is one call of the embeddings
API for one text: the vector is derived from the text and treated as it,
never logged.
See docs/mailbox-agents/concept/model-gateway.md.

The gateway also carries a message handed to another agent over A2A, at
``/a2a/<agent>`` beside the API of the models, with the same key. Of the
answer only whether it accepts is kept, and the id it names: the rest is
foreign text that is never acted on and never logged. See
docs/mailbox-agents/concept/agent-handover.md.
"""

from __future__ import annotations

import json
import math
import ssl
import time
from copy import deepcopy
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Generic, TypeVar
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ValidationError

from benethos_mailbox_common.storage import names

from ..errors import (
    AnswerRefusedError,
    BudgetSpentError,
    ConfigError,
    GatewayUnavailableError,
)

__all__ = ["Embedding", "Gateway", "Handed", "Reply", "strict_schema"]

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class Reply(Generic[T]):
    """A validated answer and what the call cost. ``request`` and ``answer``
    are the bodies as sent and received, kept only where
    PROMPT_RETENTION_DAYS says so."""

    value: T
    model: str
    tokens_in: int
    tokens_out: int
    duration_ms: int
    request: dict[str, Any]
    answer: dict[str, Any]


@dataclass(frozen=True)
class Embedding:
    """The vector of one text and what the call cost. The vector stands
    for the text: it is left out of the repr, so no error text shows it."""

    vector: tuple[float, ...] = field(repr=False)
    model: str
    tokens: int
    duration_ms: int


@dataclass(frozen=True, slots=True)
class Handed:
    """What another agent answered a message handed to it: ``accepted``,
    with the id it named for what it made when it named one, or why not
    as a code of ours, never its own words."""

    accepted: bool
    made: str | None = None
    refused: str | None = None


# The states of an A2A task that say the other agent did not take the
# message, in A2A 1.0 and in 0.3.
_NOT_TAKEN = frozenset(
    {
        "TASK_STATE_REJECTED",
        "TASK_STATE_FAILED",
        "TASK_STATE_CANCELED",
        "rejected",
        "failed",
        "canceled",
    }
)
# The longest id of what the other agent made that is kept.
_MADE = 256


def strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema of ``schema`` in the strict form structured output
    asks for: every object closed and every property required. A field
    that may be empty says so with ``null`` in its type, not by being left
    out."""
    found = deepcopy(schema.model_json_schema())

    def close(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for value in node.values():
                close(value)
        elif isinstance(node, list):
            for value in node:
                close(value)

    close(found)
    return found


class Gateway:
    """An OpenAI-compatible chat completions endpoint, for one agent's key
    and one model alias."""

    def __init__(
        self,
        base_url: str,
        key: str,
        model: str,
        *,
        timeout: float,
        allow_http: bool = False,
        verify: ssl.SSLContext | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """``verify`` replaces the roots of certifi, as an own CA needs.
        Without it, httpx verifies against its own roots."""
        _check_url(base_url, allow_http)
        self.model = model
        # A2A beside the API of the models: the URL without its /v1.
        self._root = base_url.rstrip("/").removesuffix("/v1")
        # verify is passed only when given: certificates are always checked.
        trust: dict[str, Any] = {}
        if verify is not None:
            trust["verify"] = verify
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {key}"},
            timeout=httpx.Timeout(timeout, connect=10.0),
            transport=transport,
            trust_env=False,
            **trust,
        )

    async def __aenter__(self) -> Gateway:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    def request(self, *, system: str, content: str, schema: type[T]) -> dict[str, Any]:
        """The body of one call."""
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": strict_schema(schema),
                },
            },
        }

    async def ask(self, *, system: str, content: str, schema: type[T]) -> Reply[T]:
        """One call. Raises :class:`GatewayUnavailableError` when the
        gateway is away, :class:`ConfigError` when it refuses the key or
        the alias, and :class:`AnswerRefusedError` for a request it refuses
        or an answer that does not fit ``schema``."""
        body = self.request(system=system, content=content, schema=schema)
        answer, duration_ms = await self._post("/chat/completions", body)
        value = _value(answer, schema)
        usage = answer.get("usage")
        return Reply(
            value=value,
            model=_reported(answer, self.model),
            tokens_in=_tokens(usage, "prompt_tokens"),
            tokens_out=_tokens(usage, "completion_tokens"),
            duration_ms=duration_ms,
            request=body,
            answer=answer,
        )

    async def embed(self, model: str, text: str) -> Embedding:
        """The vector of ``text`` by the embedding model the alias ``model``
        names. Raises as :meth:`ask` does: a vector that is no list of
        finite numbers, or is empty, is an answer that does not fit."""
        body = {"model": model, "input": text}
        answer, duration_ms = await self._post("/embeddings", body)
        return Embedding(
            vector=_vector(answer),
            model=_reported(answer, model),
            tokens=_tokens(answer.get("usage"), "prompt_tokens"),
            duration_ms=duration_ms,
        )

    async def _post(self, path: str, body: dict[str, Any]) -> tuple[Any, int]:
        """One request to the API of the models: its answer as JSON, and
        how long it took."""
        started = time.monotonic()
        try:
            response = await self._http.post(path, json=body)
        except httpx.TransportError as exc:
            raise GatewayUnavailableError(
                f"the gateway is away ({type(exc).__name__})"
            ) from None
        except httpx.HTTPError:
            # Such as a DecodingError: a body that says gzip and is none.
            raise AnswerRefusedError(
                "the gateway answered a body that cannot be read", reason="schema"
            ) from None
        duration_ms = int((time.monotonic() - started) * 1000)
        _check(response)
        try:
            answer = response.json()
        except (ValueError, RecursionError):
            # RecursionError: JSON nested too deep for the parser.
            raise AnswerRefusedError(
                "the gateway answered no JSON", reason="schema"
            ) from None
        return answer, duration_ms

    async def hand_over(
        self, target: str, message_id: str, parts: list[dict[str, Any]]
    ) -> Handed:
        """Send ``parts`` to the agent ``target`` as one A2A 1.0 message,
        under ``message_id``, which the other agent takes once. The parts
        are never logged: a link among them fetches a file. Raises
        :class:`GatewayUnavailableError` when no answer comes: the gateway
        or the agent behind it is away, or the time ran out. Raises
        :class:`ConfigError` for a redirect, 401, 403 and 404, as for a
        model: a fault of the setup that no message should be refused
        for."""
        message = {
            "messageId": message_id,
            "role": "ROLE_USER",
            "parts": parts,
        }
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "SendMessage",
            "params": {"message": message},
        }
        url = f"{self._root}/a2a/{quote(target, safe='')}"
        try:
            response = await self._http.post(
                url, json=body, headers={"A2A-Version": "1.0"}
            )
        except httpx.TransportError as exc:
            raise GatewayUnavailableError(
                f"the gateway is away ({type(exc).__name__})"
            ) from None
        except httpx.HTTPError:
            return Handed(accepted=False, refused="unreadable")
        status = response.status_code
        if status >= 500 or status in (408, 429):
            raise GatewayUnavailableError(f"the gateway answered {status}")
        if _budget_spent(response):
            raise BudgetSpentError("the budget of the gateway key is spent")
        if 300 <= status < 400:
            _check(response)
        if status in (401, 403, 404):
            raise ConfigError(
                f"the gateway refused the key or the agent to hand to ({status})"
            )
        if status >= 300:
            return Handed(accepted=False, refused=f"status_{status}")
        try:
            answer = response.json()
        except (ValueError, RecursionError):
            return Handed(accepted=False, refused="unreadable")
        return _handed(answer)


def _handed(answer: Any) -> Handed:
    """Whether an A2A answer accepts, in 1.0 or in 0.3: a result that is a
    message, or a task the other agent did not reject. An error, or a
    result of neither shape, does not."""
    if not isinstance(answer, dict):
        return Handed(accepted=False, refused="unreadable")
    if answer.get("error") is not None:
        return Handed(accepted=False, refused="error")
    result = answer.get("result")
    if not isinstance(result, dict):
        return Handed(accepted=False, refused="unreadable")
    kind = result.get("kind")
    task = result.get("task")
    if task is None and kind == "task":
        task = result
    if isinstance(task, dict):
        status = task.get("status")
        state = status.get("state") if isinstance(status, dict) else None
        if state in _NOT_TAKEN:
            return Handed(accepted=False, refused="rejected")
        return Handed(accepted=True, made=_made(task.get("id")))
    found = result.get("message")
    if found is None and kind == "message":
        found = result
    if isinstance(found, dict):
        return Handed(accepted=True, made=_made(found.get("messageId")))
    return Handed(accepted=False, refused="unreadable")


def _made(value: object) -> str | None:
    """An id the other agent named, kept when it is short printable text
    without a space."""
    if not isinstance(value, str) or not 0 < len(value) <= _MADE:
        return None
    if not value.isprintable() or any(c.isspace() for c in value):
        return None
    return value


def _reported(answer: Any, fallback: str) -> str:
    """The name of the model the gateway reports, which is stored: a lone
    surrogate in it becomes "?", and a NUL, which PostgreSQL stores in no
    text, is left out."""
    found = answer.get("model") if isinstance(answer, dict) else None
    named = str(found or fallback).replace("\0", "")
    return named.encode("utf-8", "replace").decode("utf-8")


def _vector(answer: Any) -> tuple[float, ...]:
    """The first vector of an answer of the embeddings API: a list of
    finite numbers, not empty."""
    try:
        found = answer["data"][0]["embedding"]
    except (KeyError, IndexError, TypeError):
        found = None
    if not isinstance(found, list) or not found:
        raise AnswerRefusedError("the answer holds no vector", reason="schema")
    values: list[float] = []
    for item in found:
        if isinstance(item, bool) or not isinstance(item, int | float):
            raise AnswerRefusedError("the vector holds no number", reason="schema")
        try:
            value = float(item)
        except OverflowError:
            value = math.inf
        if not math.isfinite(value):
            raise AnswerRefusedError(
                "the vector holds a number that is not finite", reason="schema"
            )
        values.append(value)
    return tuple(values)


#: The largest whole number SQLite stores.
MAX_TOKENS = 2**63 - 1


def _tokens(usage: object, name: str) -> int:
    """A token count of the answer's usage, 0 where it is missing, no whole
    number or below 0, and at most what SQLite stores: the call is made and
    paid, and a count the gateway garbled must not end the process before
    the step is stored."""
    if not isinstance(usage, dict):
        return 0
    try:
        return min(max(0, int(usage.get(name) or 0)), MAX_TOKENS)
    except (TypeError, ValueError, OverflowError):
        return 0


def _check(response: httpx.Response) -> None:
    status = response.status_code
    if 300 <= status < 400:
        # Redirects are not followed: the URL is the one to correct, such
        # as http where the gateway answers https.
        raise ConfigError(
            f"the gateway answered a redirect ({status}): check "
            "MAILBOX_AGENTS_GATEWAY_URL"
        )
    if status < 400:
        return
    if status >= 500 or status in (408, 429):
        raise GatewayUnavailableError(f"the gateway answered {status}")
    if status in (401, 403, 404):
        raise ConfigError(f"the gateway refused the key or the model alias ({status})")
    if _budget_spent(response):
        raise BudgetSpentError("the budget of the gateway key is spent")
    raise AnswerRefusedError(
        f"the gateway refused the request ({status})", reason="request"
    )


def _budget_spent(response: httpx.Response) -> bool:
    """Whether the gateway refused the key as its budget is spent. LiteLLM
    answers 422 with the type ``budget_exceeded``, before it asks a model,
    under ``error`` for the API of the models. For an agent it stands
    under ``error.data`` of a JSON-RPC answer (measured 2026-12-04 on
    1.110.4) or under ``error`` as well (2026-12-23 on 1.108.34). Only the
    type is read: the message names the key."""
    if response.status_code != 422:
        return False
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return False
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return False
    data = error.get("data")
    found = data.get("type") if isinstance(data, dict) else error.get("type")
    return found == "budget_exceeded"


def _check_url(url: str, allow_http: bool) -> None:
    """https anywhere, http to this machine, or anywhere when allowed: the
    key and the mail would otherwise travel unencrypted. Never a user or
    password in it: the address is named in errors."""
    try:
        parts = httpx.URL(url)
    except httpx.InvalidURL:
        raise ConfigError("MAILBOX_AGENTS_GATEWAY_URL is not a URL") from None
    if parts.userinfo:
        raise ConfigError(
            "MAILBOX_AGENTS_GATEWAY_URL must not carry a user or password"
        )
    if parts.scheme == "https" and parts.host:
        return
    if parts.scheme != "http" or not parts.host:
        raise ConfigError("MAILBOX_AGENTS_GATEWAY_URL must be an http or https URL")
    if allow_http or names.is_loopback_host(parts.host):
        return
    raise ConfigError(
        f"MAILBOX_AGENTS_GATEWAY_URL is http to {parts.host}, so the key and the "
        "mail would travel unencrypted. Use https, or set "
        "MAILBOX_AGENTS_GATEWAY_ALLOW_HTTP=true for a network you trust, such as "
        "between containers."
    )


def _value(answer: Any, schema: type[T]) -> T:
    """The content of the first choice, validated against ``schema``.

    The JSON escape of a lone surrogate passes ``json.loads`` and the
    schema, but cannot be stored as UTF-8. That of a NUL is stored, and
    PostgreSQL then reads no value out of the JSON it is in. Such an answer
    is refused, so it is counted and tried again like any other."""
    try:
        content = answer["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        kept = json.dumps(parsed, ensure_ascii=False)
        kept.encode("utf-8")
        if "\\u0000" in kept.replace("\\\\", ""):
            raise ValueError("a NUL")
        return schema.model_validate(parsed)
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        RecursionError,
        ValidationError,
    ):
        raise AnswerRefusedError(
            "the answer does not fit the schema", reason="schema"
        ) from None
