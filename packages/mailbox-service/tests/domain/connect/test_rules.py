"""Which app may start, and what its token is for (CONCEPT 7.9): decided
by the host taken apart, never by a prefix of the text."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.domain.connect import (
    NO_ADDRESS,
    OTHER_HOST,
    allowed_address,
    app_hosts,
    app_refusal,
    audience_for,
)

HOSTS = ("claude.ai", "chatgpt.com")
MCP = "https://mcp.example.org/mcp"


@pytest.mark.parametrize(
    "address",
    [
        "https://claude.ai/api/mcp/auth_callback",
        "https://CLAUDE.AI/api/mcp/auth_callback",
        "https://chatgpt.com/connector/oauth/abc",
        "https://claude.ai./api/mcp/auth_callback",
    ],
)
def test_an_address_on_an_allowed_host_is_allowed(address: str) -> None:
    assert allowed_address(address, HOSTS, loopback=False)


@pytest.mark.parametrize(
    "address",
    [
        "https://claude.ai.example.org/callback",
        "https://claude.ai@example.org/callback",
        "https://user:pass@claude.ai/callback",  # pragma: allowlist secret
        "https://example.org/claude.ai",
        "https://example.org?claude.ai",
        "https://claude.ai:8443/callback",
        "https://claude.ai:99999/callback",
        "https://claude.ai/callback#fragment",
        "http://claude.ai/callback",
        "https://xn--clude-jye.ai/callback",
        "https://cl\u0430ude.ai/callback",
        "https://evilclaude.ai/callback",
        "claude.ai/callback",
        "javascript:alert(1)",
        "https:///callback",
        "https://[/callback",
        "",
    ],
)
def test_a_host_that_only_looks_alike_is_refused(address: str) -> None:
    assert not allowed_address(address, HOSTS, loopback=True)


LOOPBACK = [
    "http://localhost/callback",
    "http://LOCALHOST:8123/callback",
    "http://127.0.0.1/callback",
    "http://127.0.0.1:53682/callback",
    "http://[::1]:3000/callback",
]


@pytest.mark.parametrize("address", LOOPBACK)
def test_this_computer_only_with_the_switch(address: str) -> None:
    assert not allowed_address(address, HOSTS, loopback=False)
    assert allowed_address(address, HOSTS, loopback=True)


@pytest.mark.parametrize(
    "address",
    [
        "http://localhost.example.org/callback",
        "http://127.0.0.1.example.org/callback",
        "http://10.0.0.1/callback",
        "https://localhost/callback",
        "ftp://localhost/callback",
    ],
)
def test_what_is_not_this_computer_over_http_is_refused(address: str) -> None:
    assert not allowed_address(address, HOSTS, loopback=True)


def test_one_address_not_allowed_refuses_the_app() -> None:
    good = "https://claude.ai/api/mcp/auth_callback"
    assert app_refusal([good], HOSTS, loopback=False) is None
    assert app_refusal([good, "https://example.org/x"], HOSTS, False) == OTHER_HOST
    assert app_refusal([], HOSTS, loopback=False) == NO_ADDRESS


def test_the_token_is_for_the_address_asked_for_when_it_is_served() -> None:
    other = "https://other.example.org/mcp"
    assert audience_for([MCP], [MCP, other]) == MCP
    assert audience_for(["HTTPS://MCP.example.org/mcp/"], [MCP]) == MCP
    assert audience_for([MCP], [MCP.replace("org/", "org:443/")]) is not None
    assert audience_for(
        ["https://xn--strae-oqa.example/mcp"], ["https://straße.example/mcp"]
    )
    assert (
        audience_for(["https://strasse.example/mcp"], ["https://straße.example/mcp"])
        is None
    )
    assert audience_for([other], [MCP]) is None
    assert audience_for(["https://mcp.example.org/mcp/x"], [MCP]) is None


def test_without_an_address_asked_the_one_set_or_none() -> None:
    assert audience_for([], [MCP]) == MCP
    assert audience_for([""], [MCP]) == MCP
    assert audience_for([], [MCP, "https://other.example.org/mcp"]) is None


def test_the_hosts_an_app_goes_back_to_read_as_a_person_does() -> None:
    assert app_hosts(
        [
            "https://xn--bcher-kva.example/back",
            "https://bücher.example/again",
            "not an address",
            "https://claude.ai/back",
        ]
    ) == ["bücher.example", "claude.ai"]
