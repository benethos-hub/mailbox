"""What every tool module shares: the record of a tool with its
annotations, the REST client all tools call, and a result of text,
images and a file. The one module of ``tools`` that imports the MCP
library."""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated, Any

from mcp.types import (
    BlobResourceContents,
    CallToolResult,
    ContentBlock,
    EmbeddedResource,
    ImageContent,
    TextContent,
)
from pydantic import Field

from ..service import MailboxClient

# What a tool answers when it hands over more than text.
ToolResult = CallToolResult

MAX_LIMIT = 50

# The parameters most tools share, each with where its value comes from.
AccountId = Annotated[
    str, Field(description="The account, by the id list_accounts names")
]
MessageId = Annotated[
    str,
    Field(
        description="A mail of that account, by the id search_messages, "
        "whats_new or get_thread answers"
    ),
]
AttachmentId = Annotated[
    str, Field(description="An attachment of that mail, by the id get_message lists")
]
DraftId = Annotated[
    str,
    Field(
        description="A draft of that account, by the id list_drafts or "
        "create_draft answers"
    ),
]
FolderId = Annotated[
    str, Field(description="A folder of that account, by the id list_folders answers")
]
Limit = Annotated[
    int, Field(ge=1, le=MAX_LIMIT, description="At most this many in one answer")
]
Cursor = Annotated[
    str | None, Field(description="next_cursor of the previous call, for more")
]


# The client of the server whose tool runs now. Each server makes its own
# in its lifespan, so two servers in one process share none. The MCP
# library runs a tool in the context of the transport that read the call,
# not of the lifespan: the server sets it around each call.
_calling: ContextVar[MailboxClient | None] = ContextVar("calling", default=None)


@contextmanager
def calling(made: MailboxClient | None) -> Iterator[None]:
    """``made`` for the tools called inside. None leaves the one around
    it: a test's, which calls a tool without a server's lifespan."""
    if made is None:
        yield
        return
    token = _calling.set(made)
    try:
        yield
    finally:
        _calling.reset(token)


def client() -> MailboxClient:
    """The REST client of the server the tool runs in."""
    found = _calling.get()
    if found is None:
        raise RuntimeError("no REST client: a tool runs inside a server's lifespan")
    return found


@dataclass(frozen=True, slots=True)
class Tool:
    fn: Callable[..., Any]
    # What a client shows to a person.
    title: str
    # Registered when the token holds any of these on at least one account.
    needs: frozenset[str]
    # What list_accounts calls tools of this kind. None for list_accounts.
    kind: str | None = None
    read_only: bool = True
    # The hints below mean something for tools that change things only.
    # Destructive: it can remove or overwrite something, or send mail.
    destructive: bool = False
    # Idempotent: the same call again changes nothing more.
    idempotent: bool = False
    # Open world: it reaches mail, which comes from and goes to anyone.
    # Only list_accounts stays inside this service.
    open_world: bool = True
    # Offered whatever the token may do, also when the service refuses
    # it, and asks the service nothing: server_status.
    always: bool = False


def reads(fn: Callable[..., Any], title: str, *needs: str, kind: str = "read") -> Tool:
    return Tool(fn, title, frozenset(needs), kind)


def changes(
    fn: Callable[..., Any],
    title: str,
    kind: str,
    *needs: str,
    destructive: bool,
    idempotent: bool,
) -> Tool:
    return Tool(
        fn,
        title,
        frozenset(needs),
        kind,
        read_only=False,
        destructive=destructive,
        idempotent=idempotent,
    )


@dataclass(frozen=True, slots=True)
class File:
    """A file handed over as itself, under a name and a type this server
    chose."""

    data: bytes
    kind: str
    uri: str


def result(
    text: str,
    images: list[tuple[bytes, str]] | None = None,
    file: File | None = None,
) -> ToolResult:
    """An answer of ``text``, then the images, then the file. The text
    comes first: a client that drops a block it cannot show still hands
    the model what the tool said."""
    content: list[ContentBlock] = [TextContent(type="text", text=text)]
    content += [
        ImageContent(type="image", data=_base64(data), mimeType=kind)
        for data, kind in images or []
    ]
    if file is not None:
        content.append(
            EmbeddedResource(
                type="resource",
                resource=BlobResourceContents(
                    uri=file.uri, mimeType=file.kind, blob=_base64(file.data)
                ),
            )
        )
    return CallToolResult(content=content)


def _base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
