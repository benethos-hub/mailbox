"""The clients a server tells that its tool list changed.

A client may ignore a notification for a capability the server did not
announce. The SDK's runners build the answer to ``initialize`` without
``tools.listChanged``, so the middleware sets it there. It also notes the
connection behind every message it sees, a list request as much as a
tool call: Claude Desktop starts a stdio server twice, and the process it
asks for the list is not the one it calls tools on.

The SDK makes a session per request and throws it away, so the
connection is what lasts. Each is noted under its caller, so a change of
one caller's tools is told to that caller's connections alone. Clients on
the protocol of 2026-07-28 learn of a change through
``subscriptions/listen`` instead, which the bus serves.

A client may call a tool after it was taken away, before it listed the
tools anew: Claude Desktop keeps a chat's list until it restarts.
``withdrawn`` answers such a call with the right that is missing.
"""

from __future__ import annotations

import logging
import weakref
from collections.abc import Awaitable, Callable, Collection, Mapping
from typing import Any

from mcp.server.connection import Connection
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.server.subscriptions import InMemorySubscriptionBus, ToolsListChanged
from mcp.types import CallToolResult, TextContent

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.listeners")

Middleware = Callable[
    [ServerRequestContext[Any, Any], CallNext], Awaitable[HandlerResult]
]


class Listeners:
    """The connections of one server, each under the id of its caller as
    ``caller_id`` names it, and the bus of its listen streams."""

    def __init__(self, caller_id: Callable[[], str] | None = None) -> None:
        self.bus = InMemorySubscriptionBus()
        self._caller_id = caller_id
        # Weak: a connection that ended goes with its client.
        self._connections: weakref.WeakKeyDictionary[Connection, str] = (
            weakref.WeakKeyDictionary()
        )

    async def middleware(
        self, ctx: ServerRequestContext[Any, Any], call_next: CallNext
    ) -> HandlerResult:
        """Notes the connection, and announces ``tools.listChanged``."""
        # The SDK names the connection of a session only privately.
        # test_listeners.py connects a real client, so a release that
        # renames it fails there and not in a client.
        who = self._caller_id() if self._caller_id is not None else ""
        self._connections[ctx.session._connection] = who
        result = await call_next(ctx)
        if ctx.method == "initialize" and isinstance(result, dict):
            tools = result.get("capabilities", {}).get("tools")
            if isinstance(tools, dict):
                tools["listChanged"] = True
        return result

    async def tell(self, caller_id: str | None = None) -> int:
        """Tells the clients of the caller ``caller_id``, else every client,
        that the tool list changed. The number of connections told, for
        the log. A listen stream is told whoever it belongs to: it lists
        anew and gets its own list, unchanged."""
        await self.bus.publish(ToolsListChanged())
        connections = [
            connection
            for connection, who in list(self._connections.items())
            if caller_id is None or who == caller_id
        ]
        for connection in connections:
            # Best effort: a connection that broke drops it and says so
            # in the SDK's log.
            await connection.send_tool_list_changed()
        return len(connections)


def withdrawn(
    kinds: Mapping[str, str | None],
    shown: Callable[[], Collection[str]],
    refused: Callable[[], bool],
    who: Callable[[], str] = str,
    *,
    per_caller: bool = False,
) -> Middleware:
    """A call of a tool of ``kinds`` that is not ``shown`` now, answered
    with the right it needs, by its kind in list_accounts' ``can``, or
    with the refused token. The MCP library would answer "Unknown tool",
    and a name not in ``kinds`` keeps that answer. The log names the
    tool and ``who`` called it, never its arguments. ``per_caller``, in
    pass-through and the way oauth, the caller's own token is meant."""

    async def middleware(
        ctx: ServerRequestContext[Any, Any], call_next: CallNext
    ) -> HandlerResult:
        name = (ctx.params or {}).get("name") if ctx.method == "tools/call" else None
        if not isinstance(name, str) or name not in kinds or name in shown():
            return await call_next(ctx)
        logger.warning(
            "a call of %s%s, which this token is not offered now", name, who()
        )
        said = _not_offered(name, kinds[name], refused(), per_caller)
        return CallToolResult(
            content=[TextContent(type="text", text=said)], is_error=True
        )

    return middleware


def _not_offered(
    name: str, kind: str | None, refused: bool, per_caller: bool = False
) -> str:
    """Why the tool ``name`` is not offered, and what helps."""
    if per_caller and (refused or kind is None):
        why = (
            "the service does not let this token ask what it may do, so it"
            " offers server_status alone."
        )
    elif refused or kind is None:
        why = (
            "the service refused this server's token, so it offers"
            " server_status alone. A new token needs a restart of the server."
        )
    else:
        why = (
            f"it needs {kind} in the can of an account (list_accounts),"
            " which none holds now."
        )
    return (
        f"{name} is not offered to this token now: {why} The client's tool"
        " list is older than the token's rights: reconnect the client, or"
        " restart it, for the tools offered now."
    )
