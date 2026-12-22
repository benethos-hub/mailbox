"""A file to attach read from the folders ``MAILBOX_MCP_ATTACH_DIRS``
names, and nothing else on the disk."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import NoReturn

from ..errors import ToolError
from ..settings import variable
from .refusals import listed, refused, within

# Paths whose first look reaches another machine or the NT namespace.
_FOREIGN = ("\\??\\", "/??/")
_SEPARATORS = "/\\"


def on_disk(source: str, filename: str, folders: tuple[Path, ...], left: int) -> bytes:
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
    try:
        first = _first(found)
    except OSError:
        # Python before 3.14 passes on that it may not look, or that a
        # name is too long.
        raise _unreadable(filename) from None
    return _content(first, filename, left, folders)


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
        f" {listed(folders)}. {_another_folder()}",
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
    except ValueError:
        # A NUL in the name.
        raise _unreadable(filename) from None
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
            within(info.st_size, filename, left)
            data = file.read(left + 1)
    except OSError:
        raise _unreadable(filename) from None
    within(len(data), filename, left)
    return data


def _no_file(filename: str, folders: tuple[Path, ...]) -> ToolError:
    return refused(
        filename,
        "there is no file of that name in the folders this server attaches"
        f" from: {listed(folders)}. {_another_folder()}",
        "no such file",
    )


def _unreadable(filename: str) -> ToolError:
    return refused(
        filename,
        "the system refused to read it. Try again later, or give its content as data.",
        "the file could not be read",
    )
