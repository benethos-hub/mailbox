"""The oauth program: its two addresses, and the start refused for each
reason by the names of the settings, never a value."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from benethos_mailbox_common.settings import files
from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.callers import Callers, Protected, Way
from benethos_mailbox_mcp.programs.oauth import OAuthSettings
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.settings import config

PUBLIC = "https://mcp.example.org/mcp"
AUTHORIZATION = "https://auth.example.org"
OAUTH = {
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
        cli.serving,
        "serve_http",
        lambda built, settings, **kwargs: served.append({**dict(settings), **kwargs}),
    )
    return served


def test_the_two_addresses_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in OAUTH.items():
        monkeypatch.setenv(name, value)
    found = config.load_settings(OAuthSettings, None)
    assert (found.public_url, found.authorization_server) == (PUBLIC, AUTHORIZATION)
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
    found = config.load_settings(OAuthSettings, env)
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
    for each, kept in OAUTH.items():
        monkeypatch.setenv(each, kept)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as caught:
        config.load_settings(OAuthSettings, None)
    said = "; ".join(files.problems(OAuthSettings, caught.value))
    assert name in said
    assert value not in said


def test_a_host_beyond_ascii_is_written_as_a_header_carries_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 401 names the address in a header, which holds ASCII alone."""
    monkeypatch.setenv("MAILBOX_MCP_PUBLIC_URL", "https://mcp.straße.example:8443/mcp")
    monkeypatch.setenv(
        "MAILBOX_MCP_AUTHORIZATION_SERVER", "https://AUTH.münchen.example"
    )
    found = config.load_settings(OAuthSettings, None)
    assert found.public_url == "https://mcp.xn--strae-oqa.example:8443/mcp"
    assert found.authorization_server == "https://auth.xn--mnchen-3ya.example"
    protected = Protected(found.public_url, found.authorization_server)
    assert b"mcp.xn--strae-oqa.example:8443" in protected.challenge(presented=False)
    assert b"xn--strae-oqa" in protected.document()


def test_a_path_beyond_ascii_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_MCP_AUTHORIZATION_SERVER", AUTHORIZATION)
    monkeypatch.setenv("MAILBOX_MCP_PUBLIC_URL", "https://mcp.example.org/größe")
    with pytest.raises(ValidationError, match="written with %"):
        config.load_settings(OAuthSettings, None)


def test_http_is_taken_for_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_MCP_PUBLIC_URL", "http://127.0.0.1:8000/mcp")
    monkeypatch.setenv("MAILBOX_MCP_AUTHORIZATION_SERVER", "http://localhost:4444")
    found = config.load_settings(OAuthSettings, None)
    assert found.public_url == "http://127.0.0.1:8000/mcp"


@pytest.mark.parametrize(
    ("variables", "named"),
    [
        (
            {"MAILBOX_MCP_TRANSPORT": "stdio"},
            "MAILBOX_MCP_TRANSPORT: Input should be 'streamable-http'",
        ),
        (
            {"MAILBOX_SERVICE_TOKEN": "a-service-token"},  # pragma: allowlist secret
            "MAILBOX_SERVICE_TOKEN is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_BEARER_TOKEN": "a-bearer-token"},  # pragma: allowlist secret
            "MAILBOX_MCP_BEARER_TOKEN is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_RIGHTS_SECONDS": "0"},
            "MAILBOX_MCP_RIGHTS_SECONDS: Input should be greater than or equal to 1",
        ),
        (
            {"MAILBOX_MCP_ATTACH_URLS": "https://files.example.org/"},
            "MAILBOX_MCP_ATTACH_URLS is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_PUBLIC_URL": ""},
            "MAILBOX_MCP_PUBLIC_URL: Value error, needed outside a catalogue",
        ),
        (
            {"MAILBOX_MCP_AUTHORIZATION_SERVER": ""},
            "MAILBOX_MCP_AUTHORIZATION_SERVER: Value error, needed outside a catalogue",
        ),
        (
            {"MAILBOX_MCP_HOST": "0.0.0.0"},
            "it needs MAILBOX_MCP_ALLOWED_HOSTS or MAILBOX_MCP_ALLOWED_ORIGINS",
        ),
    ],
)
def test_oauth_refuses_a_start_by_the_names_of_its_settings(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variables: dict[str, str],
    named: str,
) -> None:
    served = _starting(monkeypatch, **variables)
    with pytest.raises(SystemExit) as caught:
        cli.main(["oauth"])
    # A setting's rule goes to standard error, as argparse refuses.
    said = f"{caught.value} {capsys.readouterr().err}"
    assert named in said
    for value in (*variables.values(), PUBLIC, AUTHORIZATION):
        if value not in ("", "stdio", "0", "0.0.0.0"):
            assert value not in said
    assert served == []


@pytest.mark.parametrize(
    ("program", "variables"),
    [
        ("passthrough", {}),
        ("token", {"MAILBOX_MCP_PUBLIC_URL": ""}),
        ("token", {"MAILBOX_MCP_TRANSPORT": "stdio"}),
    ],
)
def test_the_addresses_are_the_oauth_programs_alone(
    monkeypatch: pytest.MonkeyPatch, program: str, variables: dict[str, str]
) -> None:
    served = _starting(monkeypatch, **variables)
    with pytest.raises(SystemExit) as caught:
        cli.main([program])
    said = str(caught.value)
    assert "MAILBOX_MCP_" in said
    assert "is a setting of the oauth program" in said
    assert "benethos-mailbox-mcp oauth" in said
    assert PUBLIC not in said
    assert AUTHORIZATION not in said
    assert served == []


def test_oauth_starts_on_loopback_without_asking_the_service(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    served = _starting(monkeypatch)
    with caplog.at_level(logging.INFO):
        cli.main(["oauth"])
    assert (
        "reached as https://mcp.example.org/mcp, each caller with "
        "the token of a connected app from https://auth.example.org"
    ) in caplog.text
    assert "fetched below the addresses the service allows each caller" in (caplog.text)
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
        cli.main(["oauth"])
    assert served == []


def test_pass_through_takes_no_connected_app(monkeypatch: pytest.MonkeyPatch) -> None:
    served = _starting(
        monkeypatch,
        MAILBOX_MCP_PUBLIC_URL="",
        MAILBOX_MCP_AUTHORIZATION_SERVER="",
    )
    cli.main(["passthrough"])
    [call] = served
    found = call["callers"]
    assert isinstance(found, Callers)
    assert found.way == Way()
