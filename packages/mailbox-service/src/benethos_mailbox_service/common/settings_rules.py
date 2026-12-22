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
from .tenants import microsoft_tenant
from .urls import (
    allowed_fetch_address,
    host_of,
    plain_http_refused,
    resource_address,
)


def database_settings(
    url: str | None, password_file: Path | None, *, read: bool = True
) -> None:
    """The rules of storage = postgres. A message names the rule, never
    what was given, which may hold a password. ``read``: whether the file
    of the password is opened to see that it holds one."""
    if not url or password_file is None:
        raise ValueError(
            "storage postgres needs database_url and database_password_file"
        )
    if read and _empty(password_file):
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


def redirect_hosts(entries: list[str]) -> list[str]:
    """``connect_redirect_hosts``: each a ``redirect_host``."""
    written = [redirect_host(each) for each in entries]
    if None in written:
        raise ValueError("connect_redirect_hosts holds a value that is no host")
    return each_once([host for host in written if host])


def attach_urls(entries: list[str]) -> list[str]:
    """``attach_urls``: each an address the service may fetch from."""
    try:
        return each_once([allowed_fetch_address(each) for each in entries])
    except ValueError as exc:
        raise ValueError(
            f"attach_urls holds a value that breaks a rule: {exc}"
        ) from None


def connect_resources(entries: list[str]) -> list[str]:
    """``connect_resources``: each the address of an MCP server."""
    try:
        return each_once([resource_address(each) for each in entries])
    except ValueError as exc:
        raise ValueError(
            f"connect_resources holds a value that breaks a rule: {exc}"
        ) from None


def account_kinds(entries: list[str], known: tuple[str, ...]) -> list[str]:
    """``providers``: each one of ``known``, in any case."""
    named = each_once([each.strip().lower() for each in entries])
    for each in named:
        if each not in known:
            raise ValueError(
                f"providers names {each!r}, not a kind of account: {', '.join(known)}"
            )
    return named


def tenant(value: str) -> str:
    """``oauth_microsoft_tenant``, common for an empty one."""
    if not microsoft_tenant(value or "common"):
        raise ValueError(
            "oauth_microsoft_tenant is common, consumers, organizations, "
            "or the id or the domain of one tenant, without https:// or a path"
        )
    return value or "common"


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
