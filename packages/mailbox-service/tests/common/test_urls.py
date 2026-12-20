"""Where a URL points, and what of it goes on."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.common.urls import (
    host_of,
    is_loopback,
    path_and_query,
    plain_http_refused,
)
from benethos_mailbox_service.config import Settings


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://Hooks.Example.org:8443/x?key=secret", "hooks.example.org"),
        ("http://[::1]:8080/", "::1"),
        ("not a url", None),
        ("http://[::1/", None),
        ("", None),
    ],
)
def test_the_host_of_a_url(url: str, host: str | None) -> None:
    assert host_of(url) == host


@pytest.mark.parametrize(
    ("url", "loopback"),
    [
        ("http://localhost:8080/ui/oauth/microsoft/callback", True),
        ("http://LOCALHOST/", True),
        ("http://127.0.0.2/", True),
        ("http://[::1]:8080/", True),
        ("https://mail.example.org/", False),
        ("http://10.0.0.1/", False),
        ("http://[::1/", False),
    ],
)
def test_a_loopback_url(url: str, loopback: bool) -> None:
    assert is_loopback(url) is loopback


@pytest.mark.parametrize(
    ("url", "rest"),
    [
        ("https://jmap.example.org/api/?a=b", "/api/?a=b"),
        ("https://jmap.example.org/api/", "/api/"),
        ("/ui/accounts?cursor=x", "/ui/accounts?cursor=x"),
        ("", ""),
    ],
)
def test_the_path_and_query(url: str, rest: str) -> None:
    assert path_and_query(url) == rest


@pytest.mark.parametrize(
    ("url", "allow_http", "refused"),
    [
        ("https://hydra.example:4445", False, False),
        ("http://127.0.0.1:4445", False, False),
        ("http://localhost:4445", False, False),
        ("http://[::1]:4445", False, False),
        ("http://hydra:4445", False, True),
        ("http://hydra:4445", True, False),
        ("ftp://hydra:4445", True, True),
        ("http://[", True, True),
        ("hydra:4445", True, True),
    ],
)
def test_plain_http_is_refused_unless_local_or_allowed(
    url: str, allow_http: bool, refused: bool
) -> None:
    """The rule, and the start of a service with that admin address."""
    assert plain_http_refused(url, allow_http) is refused

    def start() -> Settings:
        return Settings(
            _env_file=None,  # type: ignore[call-arg]
            connect_server="hydra",
            connect_admin_url=url,
            connect_allow_http=allow_http,
            connect_resources=["https://mcp.example.org/mcp"],
            public_url="https://mail.example.org",
        )

    if refused:
        with pytest.raises(ValueError, match="connect_"):
            start()
    else:
        start()
