"""The model gateway served through ``httpx.MockTransport``, and JSON as
both fakes send it. Nothing here reaches a network."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx


def escaped(status: int, body: Any) -> httpx.Response:
    """JSON with every character beyond ASCII escaped, as a service may send
    it: so a lone surrogate reaches the client as the escape it would be."""
    return httpx.Response(
        status,
        content=json.dumps(body).encode("ascii"),
        headers={"content-type": "application/json"},
    )


class FakeGateway:
    """An OpenAI-compatible chat completions endpoint with queued answers.

    An answer is a dict, sent as the JSON content of the message, a string,
    sent as the content as it is, or an ``httpx.Response``, sent whole.
    """

    def __init__(self, model: str = "reported-model") -> None:
        self.model = model
        self.answers: list[dict[str, Any] | str | httpx.Response] = []
        self.requests: list[httpx.Request] = []
        # Called while a question is answered, for what happens meanwhile.
        self.during: Callable[[], None] | None = None
        # Answers a question by its text instead of the queue, or raises.
        self.by_text: Callable[[str], dict[str, Any]] | None = None

    def answer(self, *answers: dict[str, Any] | str | httpx.Response) -> None:
        self.answers.extend(answers)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not request.url.path.endswith("/chat/completions"):
            return httpx.Response(404, json={"error": {"message": "no such path"}})
        if self.by_text is not None:
            self.answers.append(self.by_text(request.content.decode()))
        if not self.answers:
            return httpx.Response(503, json={"error": {"message": "no answer queued"}})
        if self.during is not None:
            self.during()
        found = self.answers.pop(0)
        if isinstance(found, httpx.Response):
            return found
        content = found if isinstance(found, str) else json.dumps(found)
        return escaped(
            200,
            {
                "id": "chatcmpl-1",
                "model": self.model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 15},
            },
        )
