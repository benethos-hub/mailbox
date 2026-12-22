"""The rules of the settings (``config``) that take more than a type and
a bound: those of several settings together, and how a value is written.
A message names the settings and the rule, never what was given, which
may be a secret."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from benethos_mailbox_common.settings import files
from benethos_mailbox_common.storage import server_url

from .hosts import ascii_host, is_host_name
from .urls import host_of, plain_http_refused


def database_settings(url: str | None, password_file: Path | None) -> None:
    """The rules of storage = postgres. A message names the rule, never
    what was given, which may hold a password."""
    if not url or password_file is None:
        raise ValueError(
            "storage postgres needs database_url and database_password_file"
        )
    if _empty(password_file):
        raise ValueError("database_password_file names an empty file")
    problem = server_url.url_problem(url)
    if problem is not None:
        raise ValueError(problem)


def connect_settings(
    admin_url: str | None,
    resources: list[str],
    public_url: str | None,
    allow_http: bool,
) -> None:
    """The rules of a connect server. A message names the settings,
    never what was given."""
    if not admin_url or not resources:
        raise ValueError("connect_server needs connect_admin_url and connect_resources")
    if not public_url:
        raise ValueError(
            "connect_server needs public_url: the server sends browsers to it"
        )
    scheme = urlsplit(admin_url).scheme if host_of(admin_url) else ""
    if scheme not in ("http", "https"):
        raise ValueError("connect_admin_url is no http or https address")
    if plain_http_refused(admin_url, allow_http):
        raise ValueError(
            "connect_admin_url is plain http to another host: "
            "set connect_allow_http to allow it"
        )


def each_once(entries: list[str]) -> list[str]:
    return list(dict.fromkeys(entries))


def redirect_host(value: str) -> str | None:
    """A host as a sign-in may go back to: in ASCII, lower case. None for
    a value that is no bare host, with a scheme, a port or a path, and
    for one that is no name in the DNS, such as a wildcard or a blank
    inside. An IPv4 address passes as one."""
    if any(mark in value for mark in ":/@?#[]") or not value.strip():
        return None
    written = ascii_host(value)
    if written is None or not is_host_name(written, dotted=False):
        return None
    return written


def _empty(path: Path) -> bool:
    """Whether the file holds nothing but blanks. One that cannot be read
    is not judged here: opening the database says why."""
    try:
        return not files.secret_file(path)
    except OSError:
        return False
