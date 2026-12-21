"""The way oauth of an instance (MAILBOX_MCP_CALLERS=oauth): its two
addresses, and the start refused for each reason by the names of the
settings, never a value."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from benethos_mailbox_common.settings import files
from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.callers import Callers, Way
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.settings import config

PUBLIC = "https://mcp.example.org/mcp"
AUTHORIZATION = "https://auth.example.org"
OAUTH = {
    "MAILBOX_MCP_CALLERS": "oauth",
    "MAILBOX_MCP_TRANSPORT": "streamable-http",
    "MAILBOX_MCP_PUBLIC_URL": PUBLIC,
    "MAILBOX_MCP_AUTHORIZATION_SERVER": AUTHORIZATION,
}


def _starting(
    monkeypatch: pytest.MonkeyPatch, **variables: str
) -> list[dict[str, object]]:
    """The calls of ``serve_http``, the service never asked at the start.
    A variable given as "" is unset."""

    async def asked() -> set[str]:
        raise AssertionError("the start asked the service")

    served: list[dict[str, object]] = []
    monkeypatch.delenv("MAILBOX_SERVICE_TOKEN", raising=False)
    for name, value in {**OAUTH, **variables}.items():
        if value:
            monkeypatch.setenv(name, value)
        else:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(server, "allowed_operations", asked)
    monkeypatch.setattr(
        cli.serving, "serve_http", lambda built, **kwargs: served.append(kwargs)
    )
    return served


def test_the_two_addresses_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in OAUTH.items():
        monkeypatch.setenv(name, value)
    found = config.load_settings(None)
    assert (found.callers, found.public_url, found.authorization_server) == (
        "oauth",
        PUBLIC,
        AUTHORIZATION,
    )
    assert config.variable("public_url") == "MAILBOX_MCP_PUBLIC_URL"
    assert config.variable("authorization_server") == "MAILBOX_MCP_AUTHORIZATION_SERVER"


def test_the_addresses_are_read_from_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in OAUTH:
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "".join(f"{name}={value}\n" for name, value in OAUTH.items()),
        encoding="utf-8",
    )
    found = config.load_settings(env)
    assert (found.public_url, found.authorization_server) == (PUBLIC, AUTHORIZATION)


@pytest.mark.parametrize(
    "value",
    [
        "http://mcp.example.org/mcp",
        "https://user@mcp.example.org/mcp",
        "https://mcp.example.org/mcp?x=1",
        "https://mcp.example.org/mcp#top",
        "mcp.example.org/mcp",
    ],
)
@pytest.mark.parametrize(
    "name", ["MAILBOX_MCP_PUBLIC_URL", "MAILBOX_MCP_AUTHORIZATION_SERVER"]
)
def test_an_address_is_https_without_user_query_or_fragment(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as caught:
        config.load_settings(None)
    said = "; ".join(files.problems(config.Settings, caught.value))
    assert name in said
    assert value not in said


def test_http_is_taken_for_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_MCP_PUBLIC_URL", "http://127.0.0.1:8000/mcp")
    monkeypatch.setenv("MAILBOX_MCP_AUTHORIZATION_SERVER", "http://localhost:4444")
    found = config.load_settings(None)
    assert found.public_url == "http://127.0.0.1:8000/mcp"


@pytest.mark.parametrize(
    ("variables", "named"),
    [
        (
            {"MAILBOX_MCP_TRANSPORT": "stdio"},
            "MAILBOX_MCP_CALLERS=oauth needs MAILBOX_MCP_TRANSPORT",
        ),
        (
            {"MAILBOX_SERVICE_TOKEN": "a-service-token"},  # pragma: allowlist secret
            "takes no MAILBOX_SERVICE_TOKEN or MAILBOX_SERVICE_TOKEN_FILE",
        ),
        (
            {"MAILBOX_MCP_BEARER_TOKEN": "a-bearer-token"},  # pragma: allowlist secret
            "takes no MAILBOX_MCP_BEARER_TOKEN or MAILBOX_MCP_BEARER_TOKEN_FILE",
        ),
        (
            {"MAILBOX_MCP_RIGHTS_SECONDS": "0"},
            "needs MAILBOX_MCP_RIGHTS_SECONDS above 0",
        ),
        (
            {"MAILBOX_MCP_ATTACH_URLS": "https://files.example.org/"},
            "unset MAILBOX_MCP_ATTACH_DIRS and MAILBOX_MCP_ATTACH_URLS",
        ),
        (
            {"MAILBOX_MCP_PUBLIC_URL": ""},
            "needs MAILBOX_MCP_PUBLIC_URL",
        ),
        (
            {"MAILBOX_MCP_AUTHORIZATION_SERVER": ""},
            "and MAILBOX_MCP_AUTHORIZATION_SERVER, the address",
        ),
        (
            {"MAILBOX_MCP_HOST": "0.0.0.0"},
            "it needs MAILBOX_MCP_ALLOWED_HOSTS or MAILBOX_MCP_ALLOWED_ORIGINS",
        ),
        (
            {"MAILBOX_MCP_CALLERS": "passthrough"},
            "are for MAILBOX_MCP_CALLERS=oauth alone",
        ),
        (
            {"MAILBOX_MCP_CALLERS": "fixed", "MAILBOX_MCP_AUTHORIZATION_SERVER": ""},
            "are for MAILBOX_MCP_CALLERS=oauth alone",
        ),
    ],
)
def test_oauth_refuses_a_start_by_the_names_of_its_settings(
    monkeypatch: pytest.MonkeyPatch, variables: dict[str, str], named: str
) -> None:
    served = _starting(monkeypatch, **variables)
    with pytest.raises(SystemExit) as caught:
        cli.main([])
    said = str(caught.value)
    assert named in said
    for value in (*variables.values(), PUBLIC, AUTHORIZATION):
        if value not in ("", "stdio", "0", "0.0.0.0", "passthrough", "fixed"):
            assert value not in said
    assert served == []


def test_oauth_starts_on_loopback_without_asking_the_service(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    served = _starting(monkeypatch)
    with caplog.at_level(logging.INFO):
        cli.main([])
    assert (
        "in the way oauth, as https://mcp.example.org/mcp, each caller with "
        "the token of a connected app from https://auth.example.org"
    ) in caplog.text
    [call] = served
    assert call["token"] is None
    found = call["callers"]
    assert isinstance(found, Callers)
    assert found.way == Way(PUBLIC)


def test_oauth_does_not_start_for_an_address_the_client_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _starting(
        monkeypatch,
        MAILBOX_SERVICE_URL="http://mail.example.org:8080",
        MAILBOX_SERVICE_ALLOW_HTTP="",
    )
    with pytest.raises(SystemExit, match="MAILBOX_SERVICE_URL is http to"):
        cli.main([])
    assert served == []


def test_pass_through_takes_no_connected_app(monkeypatch: pytest.MonkeyPatch) -> None:
    served = _starting(
        monkeypatch,
        MAILBOX_MCP_CALLERS="passthrough",
        MAILBOX_MCP_PUBLIC_URL="",
        MAILBOX_MCP_AUTHORIZATION_SERVER="",
    )
    cli.main([])
    [call] = served
    found = call["callers"]
    assert isinstance(found, Callers)
    assert found.way == Way()
