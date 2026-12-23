"""The start of the passthrough program: the settings it refuses by
their names, the service it never asks, the log of its start."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.serving import server

PASSTHROUGH = {"MAILBOX_MCP_TRANSPORT": "streamable-http"}


def _passing_through(
    monkeypatch: pytest.MonkeyPatch, **variables: str
) -> list[dict[str, object]]:
    """The calls of ``serve_http`` in pass-through, the service never
    asked: ``allowed_operations`` fails the test if it is."""

    async def asked() -> set[str]:
        raise AssertionError("the start asked the service")

    served: list[dict[str, object]] = []
    monkeypatch.delenv("MAILBOX_SERVICE_TOKEN", raising=False)
    for name, value in {**PASSTHROUGH, **variables}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(server, "allowed_operations", asked)
    monkeypatch.setattr(
        cli.serving,
        "serve_http",
        lambda built, settings, **kwargs: served.append({**dict(settings), **kwargs}),
    )
    return served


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
            {"MAILBOX_SERVICE_TOKEN_FILE": "token.txt"},
            "MAILBOX_SERVICE_TOKEN_FILE is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_BEARER_TOKEN": "a-bearer-token"},  # pragma: allowlist secret
            "MAILBOX_MCP_BEARER_TOKEN is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_BEARER_TOKEN_FILE": "bearer.txt"},
            "MAILBOX_MCP_BEARER_TOKEN_FILE is a setting of the token program",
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
            {"MAILBOX_MCP_ATTACH_DIRS": "outgoing"},
            "MAILBOX_MCP_ATTACH_DIRS is a setting of the token program",
        ),
        (
            {"MAILBOX_MCP_HOST": "0.0.0.0"},
            "it needs MAILBOX_MCP_ALLOWED_HOSTS or MAILBOX_MCP_ALLOWED_ORIGINS",
        ),
    ],
)
def test_passthrough_refuses_a_start_by_the_names_of_its_settings(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variables: dict[str, str],
    named: str,
) -> None:
    served = _passing_through(monkeypatch, **variables)
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough"])
    # A setting's rule goes to standard error, as argparse refuses.
    said = f"{caught.value} {capsys.readouterr().err}"
    assert named in said
    for value in variables.values():
        if value not in ("stdio", "0", "0.0.0.0"):
            assert value not in said
    assert served == []


def test_passthrough_has_no_option_of_a_folder_to_attach_from(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    served = _passing_through(monkeypatch)
    with pytest.raises(SystemExit):
        cli.main(["passthrough", "--attach-dir", str(tmp_path)])
    assert "unrecognized arguments: --attach-dir" in capsys.readouterr().err
    assert served == []


def test_passthrough_starts_on_loopback_without_asking_the_service(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    served = _passing_through(monkeypatch)
    with caplog.at_level(logging.INFO):
        cli.main(["passthrough"])
    [call] = served
    assert call["token"] is None
    assert call["callers"] is not None
    assert "each caller with an API token of its own" in caplog.text
    assert "No MAILBOX_MCP_BEARER_TOKEN set" not in caplog.text
    assert (
        "files to attach: fetched below the addresses the service allows each "
        "caller, at most 8 at once, 2 for one caller. No path is read"
    ) in caplog.text


@pytest.mark.parametrize("program", ["passthrough", "oauth"])
def test_the_largest_file_to_hand_over_reaches_the_server(
    monkeypatch: pytest.MonkeyPatch, program: str
) -> None:
    """MAILBOX_MCP_AS_FILE_BYTES in the programs per caller as well."""
    _passing_through(
        monkeypatch,
        MAILBOX_MCP_AS_FILE_BYTES="3000000",
        MAILBOX_MCP_PUBLIC_URL="http://127.0.0.1:8000/mcp",
        MAILBOX_MCP_AUTHORIZATION_SERVER="https://auth.example.org",
    )
    if program == "passthrough":
        monkeypatch.delenv("MAILBOX_MCP_PUBLIC_URL")
        monkeypatch.delenv("MAILBOX_MCP_AUTHORIZATION_SERVER")
    real = cli.serving.build_passthrough
    given: list[object] = []

    def build(*args: object, **kwargs: object) -> object:
        given.append(kwargs["as_file_bytes"])
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(cli.serving, "build_passthrough", build)
    cli.main([program])
    assert given == [3_000_000]


def test_passthrough_does_not_start_for_an_address_the_client_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _passing_through(
        monkeypatch,
        MAILBOX_SERVICE_URL="http://mail.example.org:8080",
        MAILBOX_SERVICE_ALLOW_HTTP="0",
    )
    with pytest.raises(SystemExit) as caught:
        cli.main(["passthrough"])
    assert "MAILBOX_SERVICE_URL is http to mail.example.org" in str(caught.value)
    assert served == []


def test_passthrough_on_an_open_address_needs_the_hosts_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _passing_through(
        monkeypatch,
        MAILBOX_MCP_HOST="0.0.0.0",
        MAILBOX_MCP_ALLOWED_HOSTS="mcp.example.org",
    )
    cli.main(["passthrough"])
    assert [call["host"] for call in served] == ["0.0.0.0"]
