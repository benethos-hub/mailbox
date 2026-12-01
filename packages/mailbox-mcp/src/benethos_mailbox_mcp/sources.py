"""The files a tool attaches by ``source`` instead of their content. A
path is read from the one folder ``MAILBOX_MCP_ATTACH_DIR`` names, and
nothing else on the disk. Neither is allowed unless set. No answer and
no log line names the folder, a path or a file's name.

Every refusal is a ``ToolError``, the one error whose text reaches the
model. It names the file by the caller's ``filename``, says that nothing
was saved or sent, and what helps next.
"""

from __future__ import annotations

import logging
import os
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import anyio

from .config import Address, variable
from .errors import ToolError

logger = logging.getLogger(__name__)

# What the service takes for the new files of one mail together.
# tests/test_api_names.py holds it to the service's number.
MAX_BYTES = 25 * 1024 * 1024
_MIB = 1024 * 1024

# A scheme of two letters or more: a URL. A drive letter is one.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")
# Paths whose first look reaches another machine or the NT namespace.
_FOREIGN = ("\\??\\", "/??/")
_SEPARATORS = "/\\"

_NOTHING = "Nothing was saved or sent."


@dataclass(frozen=True, slots=True)
class Allowed:
    """Where a tool may take a file from: the folder, the addresses.
    Neither by default."""

    folder: Path | None = None
    addresses: tuple[Address, ...] = ()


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
    """Whether a folder is set, at start, never which."""
    if allowed.folder is None:
        logger.info("files to attach: no path is read")
    else:
        logger.info(
            "files to attach: read from the folder of %s", variable("attach_dir")
        )


async def read(source: str, filename: str, left: int) -> bytes:
    """The content of the file ``source`` names, at most ``left`` bytes,
    for the attachment ``filename``."""
    if source[:5].lower() == "file:":
        raise _refused(filename, "a file: URL is not read.", "a file: URL was given")
    if _SCHEME.match(source):
        raise _refused(
            filename,
            f"this server fetches no URL ({variable('attach_urls')} is not set)."
            " Give its content as data instead.",
            "a URL was given, no address is set",
        )
    folder = (_allowed.get() or Allowed()).folder
    data = await anyio.to_thread.run_sync(_on_disk, source, filename, folder, left)
    logger.info("attached a file read from disk: %d bytes", len(data))
    return data


def _on_disk(source: str, filename: str, folder: Path | None, left: int) -> bytes:
    """The file at ``source`` in ``folder``, a relative path counted from
    there. Checked as text first, then resolved once, compared, and that
    resolved path read."""
    if folder is None:
        raise _refused(
            filename,
            "this server reads no file from its disk"
            f" ({variable('attach_dir')} is not set). Give its content as data"
            " instead.",
            "a path was given, no folder is set",
        )
    if source.startswith(_FOREIGN) or (
        len(source) > 1 and source[0] in _SEPARATORS and source[1] in _SEPARATORS
    ):
        raise _refused(filename, "a network path is not read.", "a network path")
    try:
        resolved = (folder / source).resolve()
    except (OSError, RuntimeError, ValueError):
        raise _unreadable(filename) from None
    if not resolved.is_relative_to(folder):
        raise _refused(
            filename,
            "the path lies outside the folder this server attaches from.",
            "a path outside the folder",
        )
    return _content(resolved, filename, left)


def _content(path: Path, filename: str, left: int) -> bytes:
    """The bytes of the regular file at ``path``, its size checked before
    its content is read."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        handle = os.open(path, flags)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        raise _no_file(filename) from None
    except OSError:
        # Windows refuses to open a folder as it refuses a locked file.
        if path.is_dir():
            raise _no_file(filename) from None
        raise _unreadable(filename) from None
    try:
        with os.fdopen(handle, "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise _no_file(filename)
            _within(info.st_size, filename, left)
            data = file.read(left + 1)
    except OSError:
        raise _unreadable(filename) from None
    _within(len(data), filename, left)
    return data


def _within(size: int, filename: str, left: int) -> None:
    """Refuses an empty file, and one larger than ``left``."""
    if size == 0:
        raise _refused(filename, "the file is empty.", "an empty file")
    if size > left:
        raise too_large(filename, size, left)


def too_large(filename: str, size: int, left: int) -> ToolError:
    """``filename`` holds ``size`` bytes, where ``left`` are left."""
    return _refused(
        filename,
        f"{_amount(size)} is more than the {_amount(max(left, 0))} left of the"
        f" {MAX_BYTES // _MIB} MiB the files of one mail take together.",
        "a file too large",
    )


def _amount(size: int) -> str:
    """``size`` in MiB, below a tenth of one in bytes."""
    return f"{size / _MIB:.1f} MiB" if size >= _MIB // 10 else f"{size} bytes"


def _no_file(filename: str) -> ToolError:
    return _refused(
        filename,
        "there is no file of that name in the folder this server attaches from.",
        "no such file",
    )


def _unreadable(filename: str) -> ToolError:
    return _refused(
        filename,
        "the system refused to read it. Try again later, or give its content as data.",
        "the file could not be read",
    )


def _refused(filename: str, said: str, kind: str) -> ToolError:
    """The refusal of the file ``filename``, as the model reads it, and
    ``kind`` for the log."""
    return ToolError(f"{filename}: {said} {_NOTHING}", kind)
