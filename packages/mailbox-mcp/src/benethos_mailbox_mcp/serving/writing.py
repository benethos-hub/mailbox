"""How an answer is written over HTTP: piece by piece, as fast as its
client takes it, and only for so long.

The MCP library hands a whole answer to uvicorn at once, which keeps what
the client did not take yet. So a client that asks for one file after
another and reads none would fill the memory of the server. In pieces the
request lasts until its client took the answer, which is what a tool
waits for that lets one file out at a time (``tools.answered``).
"""

from __future__ import annotations

import logging
from typing import Any

import anyio
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..tools import Answer, answering

logger = logging.getLogger(__name__)

# The bytes handed to the web server at once. It waits with the next
# while it still holds that many.
PIECE = 64 * 1024
# How long a client may take for one answer. Its connection is closed
# then, so a client that stopped reading holds nothing for good.
WRITE_SECONDS = 60
# Where the answer to a request stands in its ASGI scope.
_IN_SCOPE = "benethos_mailbox_mcp.answer"


def in_pieces(app: ASGIApp) -> ASGIApp:
    """``app``, its answers written in pieces of ``PIECE``, each answer
    within ``WRITE_SECONDS``. A stream that stays open for the server's
    notices is held to it for each notice, not for the time between."""

    async def served(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        answer = Answer()
        # A ping of a stream may not stand between two pieces.
        one = anyio.Lock()

        async def written(message: Message) -> None:
            if message["type"] != "http.response.body":
                await send(message)
                return
            async with one:
                with anyio.move_on_after(WRITE_SECONDS) as limit:
                    await _written(message, send)
            if limit.cancelled_caught:
                logger.warning(
                    "a client did not take its answer within %d seconds: "
                    "the connection is closed",
                    WRITE_SECONDS,
                )
                request.cancel()
                await anyio.lowlevel.checkpoint()

        try:
            with anyio.CancelScope() as request:
                await app({**scope, _IN_SCOPE: answer}, receive, written)
        finally:
            answer.end()

    return served


async def _written(message: Message, send: Send) -> None:
    body, more = message.get("body", b""), message.get("more_body", False)
    last = max(0, len(body) - 1) // PIECE * PIECE
    for start in range(0, last, PIECE):
        piece = body[start : start + PIECE]
        await send({**message, "body": piece, "more_body": True})
    await send({**message, "body": body[last:], "more_body": more})


async def answered(
    ctx: ServerRequestContext[Any, Any], call_next: CallNext
) -> HandlerResult:
    """Each request with its answer known to the tools, where it came
    through ``in_pieces``."""
    scope = getattr(ctx.request, "scope", None)
    found = scope.get(_IN_SCOPE) if isinstance(scope, dict) else None
    with answering(found if isinstance(found, Answer) else None):
        return await call_next(ctx)
