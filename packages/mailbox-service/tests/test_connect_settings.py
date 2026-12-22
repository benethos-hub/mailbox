"""The settings of connected apps: read, and what a start refuses."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.cli import main
from benethos_mailbox_service.config import Settings

# A connect server as it may start, on a database server. A case changes
# one of them.
CONNECT = {
    "MAILBOX_SERVICE_CONNECT_SERVER": "hydra",
    "MAILBOX_SERVICE_CONNECT_ADMIN_URL": "http://127.0.0.1:4445",
    "MAILBOX_SERVICE_CONNECT_RESOURCES": '["https://mcp.example.org/mcp"]',
    "MAILBOX_SERVICE_PUBLIC_URL": "https://mail.example.org",
    "MAILBOX_SERVICE_STORAGE": "memory",
}


@pytest.mark.parametrize(
    ("settings", "named"),
    [
        ({**CONNECT, "MAILBOX_SERVICE_CONNECT_ADMIN_URL": ""}, "connect_admin_url"),
        ({**CONNECT, "MAILBOX_SERVICE_CONNECT_RESOURCES": "[]"}, "connect_resources"),
        ({**CONNECT, "MAILBOX_SERVICE_PUBLIC_URL": ""}, "public_url"),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_ADMIN_URL": "http://hydra:4445"},
            "connect_allow_http",
        ),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_ADMIN_URL": "ftp://hydra"},
            "connect_admin_url",
        ),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_RESOURCES": '["http://mcp.example"]'},
            "connect_resources",
        ),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS": '["https://x.ai"]'},
            "connect_redirect_hosts",
        ),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS": '["x.ai:443"]'},
            "connect_redirect_hosts",
        ),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS": '["*.claude.ai"]'},
            "connect_redirect_hosts",
        ),
        (
            {**CONNECT, "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS": '["claude ai"]'},
            "connect_redirect_hosts",
        ),
        ({**CONNECT, "MAILBOX_SERVICE_STORAGE": "sqlite"}, "storage postgres"),
        ({**CONNECT, "MAILBOX_SERVICE_STORAGE": "memory"}, "storage postgres"),
    ],
)
def test_a_start_that_cannot_work_names_the_setting(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    settings: dict[str, str],
    named: str,
) -> None:
    import uvicorn

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("the service must not start")

    monkeypatch.setattr(uvicorn.Server, "run", never)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert main(["serve"]) == 1
    assert named in capsys.readouterr().err


def test_the_connect_settings_are_read() -> None:
    found = Settings(
        _env_file=None,  # type: ignore[call-arg]
        connect_server="hydra",
        connect_admin_url="http://hydra:4445",
        connect_allow_http=True,
        connect_resources=["https://mcp.example.org/mcp"],
        connect_redirect_hosts=["Claude.AI", "bücher.example"],
        public_url="https://mail.example.org",
    )
    assert found.connect_redirect_hosts == ["claude.ai", "xn--bcher-kva.example"]
    by_address = Settings(
        _env_file=None,  # type: ignore[call-arg]
        connect_redirect_hosts=["127.0.0.1", "localhost"],
    )
    assert by_address.connect_redirect_hosts == ["127.0.0.1", "localhost"]
    assert (found.connect_loopback, found.connect_second_factor) == (False, True)
    assert Settings(_env_file=None).connect_redirect_hosts == [  # type: ignore[call-arg]
        "claude.ai",
        "chatgpt.com",
    ]


def test_without_a_connect_server_its_address_plays_no_part() -> None:
    """The MCP servers are checked all the same: one named later would
    not start on them."""
    found = Settings(
        _env_file=None,  # type: ignore[call-arg]
        connect_admin_url="ftp://anything",
    )
    assert found.connect_server is None
