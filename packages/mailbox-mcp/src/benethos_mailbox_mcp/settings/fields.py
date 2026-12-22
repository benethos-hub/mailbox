"""The kinds of value the settings of the programs hold, and their
rules: folders to attach from, addresses, a token read from a file.
Each error names the rule, never the value."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, BeforeValidator

from benethos_mailbox_common.settings import files
from benethos_mailbox_common.values import urls


def attach_folders(value: str) -> list[str]:
    """The folders of ``MAILBOX_MCP_ATTACH_DIRS``: between commas, a folder
    with a comma in its name in double quotes by the rules of csv, a double
    quote in it doubled. Blanks around each taken off, an empty one left
    out. A tab or a line break is refused: a settings file makes them of
    ``\\t`` and ``\\n`` in a value written in double quotes."""
    if any(char in value for char in "\t\r\n"):
        raise ValueError(
            "a folder holds no tab or line break: in a settings file, write"
            " the folders without double quotes around the whole value"
        )
    rows = list(csv.reader([value], skipinitialspace=True))
    return [each.strip() for each in (rows[0] if rows else []) if each.strip()]


def _folders_listed(value: object) -> object:
    """A text from the environment or a file as ``attach_folders``, a list given
    in code or on the command line as it is, an empty text in it left out:
    ``Path("")`` would be the working directory."""
    if isinstance(value, str):
        return attach_folders(value)
    if isinstance(value, list):
        return [each for each in value if not isinstance(each, str) or each.strip()]
    return value


# A list of folders, read by ``attach_folders``.
Folders = Annotated[list[Path], files.NoDecode, BeforeValidator(_folders_listed)]


def folders_of_their_own(value: list[Path]) -> list[Path]:
    """Each folder resolved, ``~`` too, and each once, in the order
    given. None the root of a file system or the home folder, which
    hold far more than may leave. An error names the entry by its
    number, never its path."""
    found: list[Path] = []
    for number, each in enumerate(value, start=1):
        folder = _folder_of_its_own(each, number)
        if folder not in found:
            found.append(folder)
    return found


def _folder_of_its_own(value: Path, number: int) -> Path:
    """``value`` resolved, a folder that exists and is not the root of a
    file system, the home folder or a folder that holds it."""
    try:
        folder = value.expanduser().resolve()
        home = Path.home().resolve()
    except (OSError, RuntimeError):
        raise ValueError(f"folder {number} cannot be found") from None
    if not folder.is_dir():
        raise ValueError(f"folder {number} is not a folder that exists")
    if folder.parent == folder or home.is_relative_to(folder):
        raise ValueError(
            f"folder {number}: a folder of its own, not the root of a drive"
            " or the home folder"
        )
    return folder


def attach_addresses(value: list[str]) -> list[str]:
    """Each address as ``address`` takes it apart, no query, and http
    only for this machine."""
    for each in value:
        found = urls.fetch_address(each)
        if found.scheme == "http" and found.host not in urls.LOOPBACK:
            raise ValueError("http only for 127.0.0.1, ::1 or localhost")
    return value


def public(value: str) -> str:
    """An address clients reach: https, http only for this machine, no
    user, query or fragment, its host in ASCII, as a header carries it.
    The error names the rule, never the address."""
    found = urls.fetch_address(value)
    if found.scheme == "http" and found.host not in urls.LOOPBACK:
        raise ValueError("https, http only for 127.0.0.1, ::1 or localhost")
    if value.isascii():
        return value
    parts = urlsplit(value)
    host = ascii_host(found.host)
    if host is None:
        raise ValueError("not an address")
    if not parts.path.isascii():
        raise ValueError("a path beyond ASCII is written with %")
    port = "" if parts.port is None else f":{parts.port}"
    return f"{found.scheme}://{host}{port}{parts.path}"


def ascii_host(host: str) -> str | None:
    """``host`` in lower case, without a trailing dot, in ASCII as the
    document of the protected resource writes it (IDNA 2008). None for a
    name that cannot be written so."""
    if host.isascii():
        return host.lower().rstrip(".")
    try:
        written = AnyHttpUrl(f"https://{host}/").host
    except ValueError:
        return None
    return written.rstrip(".") if written else None


def read_token(path: Path) -> str:
    """The token in the file at ``path``, without the blanks around it."""
    try:
        found = files.secret_file(path)
    except (OSError, UnicodeDecodeError):
        raise ValueError("the file cannot be read") from None
    if not found:
        raise ValueError("the file holds no token")
    return found
