"""A service that answers /v1/me per token, for the tests of a server
whose callers each bring their own token."""

from __future__ import annotations

from typing import Any

import anyio
import httpx

from benethos_mailbox_client import MailboxClient

from .rights_helpers import ME, me_with

ALICE = "token-of-alice"  # pragma: allowlist secret
BOB = "token-of-bob"  # pragma: allowlist secret


class Service:
    """``/v1/me`` per token: an answer, a status, or no answer while
    ``down``. Counts the requests per token and the clients closed."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, dict[str, Any]]] = {
            ALICE: (200, {**ME, "user_id": "usr_alice"}),
            BOB: (200, {**me_with("share_attachment"), "user_id": "usr_bob"}),
        }
        self.asked: dict[str, int] = {}
        self.down = False
        self.closed = 0
        self.gate: anyio.Event | None = None

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        token = request.headers["authorization"].removeprefix("Bearer ")
        self.asked[token] = self.asked.get(token, 0) + 1
        if self.gate is not None:
            await self.gate.wait()
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        status, body = self.answers.get(
            token, (401, {"error": {"code": "unauthorized", "message": "no"}})
        )
        headers = {"Retry-After": "7"} if status == 429 else {}
        return httpx.Response(status, json=body, headers=headers)

    def connect(self, token: str) -> MailboxClient:
        service = self

        class Counted(MailboxClient):
            async def aclose(self) -> None:
                service.closed += 1
                await super().aclose()

        return Counted("https://mail.test", token, transport=httpx.MockTransport(self))
