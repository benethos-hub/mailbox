"""The files a tool attaches by ``source`` instead of their content. A
path is read from the folders ``MAILBOX_MCP_ATTACH_DIRS`` names, and
nothing else on the disk. A URL is fetched only below an address of
``MAILBOX_MCP_ATTACH_URLS``. Neither is allowed unless set. For a
caller of the programs per caller no path is read, and a URL is fetched
below the addresses the service names for that caller, with refusals
that name no setting of this server. No log line
names a folder, a path, a URL or a file's name. A refusal names the
folders or the addresses that are allowed, never the path or the URL
given, which may carry a secret.

Every refusal is a ``ToolError``, the one error whose text reaches the
model. It names the file by the caller's ``filename``, says that nothing
was saved or sent, and what helps next.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import anyio
import httpx

from benethos_mailbox_common.values import urls

from ..settings import variable
from .fetch import Fetches, fetched
from .folders import on_disk
from .refusals import refused

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.sources")

# A scheme of two letters or more and ``//``: a URL. A drive letter is
# one letter, and a name such as ``notes:v2.txt`` has no ``//``.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+://")


# How a URL is fetched: over the network, or a test's mock.
Fetching = httpx.AsyncBaseTransport


@dataclass(frozen=True, slots=True)
class Allowed:
    """Where a tool may take a file from: the folders, in the order a
    relative path is looked for in them, the addresses. Neither by
    default."""

    folders: tuple[Path, ...] = ()
    addresses: tuple[urls.FetchAddress, ...] = ()
    # How a URL is fetched. None: over the network, a test's mock else.
    transport: Fetching | None = None
    # How many are fetched at once, shared by every caller of a server,
    # and the caller a fetch counts for. None: no cap, no caller.
    fetches: Fetches | None = None
    caller: str | None = None

    @property
    def for_a_caller(self) -> bool:
        """Whether it holds for one caller of a program per caller, whose
        refusals name no setting of this server."""
        return self.caller is not None


# What the server whose tool runs now allows. Set around each call, as
# the REST client is (``tools.calling``).
_allowed: ContextVar[Allowed | None] = ContextVar("allowed", default=None)


@contextmanager
def allowing(allowed: Allowed | None) -> Iterator[None]:
    """``allowed`` for the tools called inside. None leaves the one
    around it."""
    if allowed is None:
        yield
        return
    token = _allowed.set(allowed)
    try:
        yield
    finally:
        _allowed.reset(token)


def started(allowed: Allowed) -> None:
    """At start, how many folders are set, never which, and the hosts a
    URL is fetched from."""
    if not allowed.folders:
        logger.info("files to attach: no path is read")
    else:
        logger.info(
            "files to attach: read from %d folder(s) of %s",
            len(allowed.folders),
            variable("attach_dirs"),
        )
    if allowed.addresses:
        hosts = sorted({f"{a.scheme}://{a.host}:{a.port}" for a in allowed.addresses})
        logger.info("files to attach: fetched from %s", ", ".join(hosts))
    else:
        logger.info("files to attach: no URL is fetched")


def started_per_caller(fetches: Fetches) -> None:
    """At the start of a program per caller: where a file to attach comes
    from, naming no address, and how many are fetched at once."""
    logger.info(
        "files to attach: fetched below the addresses the service allows "
        "each caller, at most %d at once, %d for one caller. No path is read",
        fetches.at_once,
        fetches.per_caller or fetches.at_once,
    )


async def read(source: str, filename: str, left: int) -> bytes:
    """The content of the file ``source`` names, at most ``left`` bytes,
    for the attachment ``filename``."""
    if source[:5].lower() == "file:":
        raise refused(filename, "a file: URL is not read.", "a file: URL was given")
    allowed = _allowed.get() or Allowed()
    if _SCHEME.match(source):
        return await fetched(
            source,
            filename,
            allowed.addresses,
            allowed.transport,
            left,
            fetches=allowed.fetches,
            caller=allowed.caller,
        )
    if allowed.for_a_caller:
        raise refused(
            filename,
            "this server reads no file from its disk. Give a URL or its content"
            " as data instead.",
            "a path was given",
        )
    folders = allowed.folders
    data = await anyio.to_thread.run_sync(on_disk, source, filename, folders, left)
    logger.info("attached a file read from disk: %d bytes", len(data))
    return data
