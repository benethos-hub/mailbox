"""The files a tool attaches by ``source`` instead of their content. A
path is read from the folders ``MAILBOX_MCP_ATTACH_DIRS`` names, and
nothing else on the disk. A URL is fetched only below an address of
``MAILBOX_MCP_ATTACH_URLS``. Neither is allowed unless set. No log line
names a folder, a path, a URL or a file's name. A refusal names the
folders or the addresses that are allowed, never the path or the URL
given, which may carry a secret.

Every refusal is a ``ToolError``, the one error whose text reaches the
model. It names the file by the caller's ``filename``, says that nothing
was saved or sent, and what helps next.
"""

from __future__ import annotations

import logging
import os
import re
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import anyio
import httpx

from ..addresses import LOOPBACK, Address, address
from ..errors import ToolError
from ..settings import variable

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.sources")

# What the service takes for the new files of one mail together.
# tests/test_api_names.py holds it to the service's number.
MAX_BYTES = 25 * 1024 * 1024
_MIB = 1024 * 1024

# A scheme of two letters or more and ``//``: a URL. A drive letter is
# one letter, and a name such as ``notes:v2.txt`` has no ``//``.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+://")
# Paths whose first look reaches another machine or the NT namespace.
_FOREIGN = ("\\??\\", "/??/")
_SEPARATORS = "/\\"

_NOTHING = "Nothing was saved or sent."
# The folders or addresses a refusal names at most, the rest counted.
SHOWN = 5

# One fetch, connecting and reading together.
FETCH_SECONDS = 30
_REDIRECTS = range(300, 400)
_SERVER_ERRORS = range(500, 600)


@dataclass(frozen=True, slots=True)
class Allowed:
    """Where a tool may take a file from: the folders, in the order a
    relative path is looked for in them, the addresses. Neither by
    default."""

    folders: tuple[Path, ...] = ()
    addresses: tuple[Address, ...] = ()
    # How a URL is fetched. None: over the network, a test's mock else.
    transport: httpx.AsyncBaseTransport | None = None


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


async def read(source: str, filename: str, left: int) -> bytes:
    """The content of the file ``source`` names, at most ``left`` bytes,
    for the attachment ``filename``."""
    if source[:5].lower() == "file:":
        raise refused(filename, "a file: URL is not read.", "a file: URL was given")
    allowed = _allowed.get() or Allowed()
    if _SCHEME.match(source):
        return await _fetched(source, filename, allowed, left)
    folders = allowed.folders
    data = await anyio.to_thread.run_sync(_on_disk, source, filename, folders, left)
    logger.info("attached a file read from disk: %d bytes", len(data))
    return data


async def _fetched(source: str, filename: str, allowed: Allowed, left: int) -> bytes:
    """The file at the URL ``source``, held to the addresses ``allowed``
    names before anything is asked."""
    if not allowed.addresses:
        raise refused(
            filename,
            f"this server fetches no URL ({variable('attach_urls')} is not set)."
            " Give its content as data instead.",
            "a URL was given, no address is set",
        )
    try:
        wanted = address(source, query=True)
    except ValueError:
        wanted = None
    if wanted is None or not any(a.covers(wanted) for a in allowed.addresses):
        logger.info("a file to attach was not fetched: not under an allowed address")
        raise refused(
            filename,
            "the URL lies under none of the addresses this server fetches from:"
            f" {_listed(allowed.addresses)}. Another one goes into"
            f" {variable('attach_urls')}. Nothing was requested.",
            "a URL outside the addresses",
        )
    began = time.monotonic()
    try:
        data = await _download(source, filename, wanted, allowed.transport, left)
    except ToolError as exc:
        logger.info(
            "a file to attach was not fetched over %s from %s: %s",
            wanted.scheme,
            wanted.host,
            exc.kind,
        )
        raise
    logger.info(
        "fetched a file to attach over %s from %s: %d bytes in %d ms",
        wanted.scheme,
        wanted.host,
        len(data),
        (time.monotonic() - began) * 1000,
    )
    return data


async def _download(
    source: str,
    filename: str,
    wanted: Address,
    transport: httpx.AsyncBaseTransport | None,
    left: int,
) -> bytes:
    """The body of a GET of ``source``: no token, no redirect followed,
    no proxy for this machine, nothing compressed, at most ``left``
    bytes, and all of it within ``FETCH_SECONDS``."""
    try:
        with anyio.fail_after(FETCH_SECONDS):
            async with (
                httpx.AsyncClient(
                    transport=transport,
                    follow_redirects=False,
                    timeout=FETCH_SECONDS,
                    trust_env=wanted.host not in LOOPBACK,
                    headers={"Accept-Encoding": "identity"},
                ) as http,
                http.stream("GET", source) as response,
            ):
                return await _body(response, filename, wanted.host, left)
    except (TimeoutError, httpx.TransportError):
        raise refused(
            filename,
            f"{wanted.host} could not be reached or did not answer in time. Try"
            " again, or give its content as data.",
            "the host could not be reached",
        ) from None


async def _body(response: httpx.Response, filename: str, host: str, left: int) -> bytes:
    """The body of a ``response`` of 200, unchanged, checked before and
    while it is read. Nothing of another answer reaches the model."""
    status = response.status_code
    if status != httpx.codes.OK:
        said = f"{host} answered {status}."
        if status in _REDIRECTS:
            said += " No redirect is followed."
        elif status in _SERVER_ERRORS:
            said += " Try again later."
        else:
            said += " A link that ran out answers so."
        raise refused(filename, said, f"the URL answered {status}")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise refused(
            filename, "the answer came compressed, which is not taken.", "compressed"
        )
    length = response.headers.get("content-length", "")
    if length.isdigit():
        _within(int(length), filename, left)
    data = bytearray()
    # It decodes nothing: an encoding other than identity was refused.
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > left:
            raise too_large(filename, len(data), left)
    _within(len(data), filename, left)
    return bytes(data)


def _on_disk(source: str, filename: str, folders: tuple[Path, ...], left: int) -> bytes:
    """The file at ``source`` in one of ``folders``. Checked as text first,
    then resolved once, compared, and that resolved path read."""
    if not folders:
        raise refused(
            filename,
            "this server reads no file from its disk"
            f" ({variable('attach_dirs')} is not set). Give its content as data"
            " instead.",
            "a path was given, no folder is set",
        )
    if source.startswith(_FOREIGN) or (
        len(source) > 1 and source[0] in _SEPARATORS and source[1] in _SEPARATORS
    ):
        raise refused(filename, "a network path is not read.", "a network path")
    try:
        if Path(source).is_absolute():
            resolved = Path(source).resolve()
            if not any(resolved.is_relative_to(f) for f in folders):
                _outside(filename, folders)
            return _content(resolved, filename, left, folders)
        found = [(folder / source).resolve() for folder in folders]
    except (OSError, RuntimeError, ValueError):
        raise _unreadable(filename) from None
    # Outside a folder, by a .. or a link, whether the file exists or not.
    if any(not path.is_relative_to(f) for path, f in zip(found, folders, strict=True)):
        _outside(filename, folders)
    return _content(_first(found), filename, left, folders)


def _first(found: list[Path]) -> Path:
    """The first of the paths ``found`` that is a file, else the first that
    exists, which ``_content`` then refuses as it is, else the first."""
    for wanted in (Path.is_file, Path.exists):
        for path in found:
            if wanted(path):
                return path
    return found[0]


def _outside(filename: str, folders: tuple[Path, ...]) -> NoReturn:
    raise refused(
        filename,
        "the path lies outside the folders this server attaches from:"
        f" {_listed(folders)}. {_another_folder()}",
        "a path outside the folders",
    )


def _another_folder() -> str:
    return f"Another one goes into {variable('attach_dirs')}."


def _content(path: Path, filename: str, left: int, folders: tuple[Path, ...]) -> bytes:
    """The bytes of the regular file at ``path``, its size checked before
    its content is read."""
    # O_NONBLOCK: a pipe opens at once and is refused below as no file,
    # where waiting for a writer would hold the call. A file ignores it.
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    try:
        handle = os.open(path, flags)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        raise _no_file(filename, folders) from None
    except OSError:
        # Windows refuses to open a folder as it refuses a locked file.
        if path.is_dir():
            raise _no_file(filename, folders) from None
        raise _unreadable(filename) from None
    # Asked of the open handle: on Linux a folder opens, and only the file
    # object made from it would refuse.
    try:
        info = os.fstat(handle)
    except OSError:
        os.close(handle)
        raise _unreadable(filename) from None
    if not stat.S_ISREG(info.st_mode):
        os.close(handle)
        raise _no_file(filename, folders)
    try:
        with os.fdopen(handle, "rb") as file:
            _within(info.st_size, filename, left)
            data = file.read(left + 1)
    except OSError:
        raise _unreadable(filename) from None
    _within(len(data), filename, left)
    return data


def _within(size: int, filename: str, left: int) -> None:
    """Refuses an empty file, and one larger than ``left``."""
    if size == 0:
        raise refused(filename, "the file is empty.", "an empty file")
    if size > left:
        raise too_large(filename, size, left)


def too_large(filename: str, size: int, left: int) -> ToolError:
    """``filename`` holds ``size`` bytes, where ``left`` are left."""
    return refused(
        filename,
        f"{_amount(size)} is more than the {_amount(max(left, 0))} left of the"
        f" {MAX_BYTES // _MIB} MiB the files of one mail take together.",
        "a file too large",
    )


def _amount(size: int) -> str:
    """``size`` in MiB, below a tenth of one in bytes."""
    return f"{size / _MIB:.1f} MiB" if size >= _MIB // 10 else f"{size} bytes"


def _no_file(filename: str, folders: tuple[Path, ...]) -> ToolError:
    return refused(
        filename,
        "there is no file of that name in the folders this server attaches"
        f" from: {_listed(folders)}. {_another_folder()}",
        "no such file",
    )


def _unreadable(filename: str) -> ToolError:
    return refused(
        filename,
        "the system refused to read it. Try again later, or give its content as data.",
        "the file could not be read",
    )


def _listed(allowed: tuple[object, ...]) -> str:
    """The first ``SHOWN`` of ``allowed``, the rest counted."""
    shown = ", ".join(str(each) for each in allowed[:SHOWN])
    more = len(allowed) - SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def refused(filename: str, said: str, kind: str) -> ToolError:
    """The refusal of the file ``filename``, as the model reads it, and
    ``kind`` for the log."""
    return ToolError(f"{filename}: {said} {_NOTHING}", kind)
