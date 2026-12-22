"""Addresses taken apart and compared part by part."""

from __future__ import annotations

import pytest

from benethos_mailbox_common.values import urls as addresses


def test_an_address_covers_its_paths_segment_by_segment() -> None:
    prefix = addresses.fetch_address("https://files.example.org/shared/")
    assert prefix.covers(
        addresses.fetch_address("https://files.example.org/shared/a.pdf")
    )
    assert prefix.covers(
        addresses.fetch_address("https://FILES.example.org:443/shared/x")
    )
    for other in (
        "https://files.example.org/shared-not/a.pdf",
        "https://files.example.org.elsewhere.example/shared/a.pdf",
        "https://files.example.org:8443/shared/a.pdf",
        "http://files.example.org/shared/a.pdf",
        "https://files.example.org/",
    ):
        assert not prefix.covers(addresses.fetch_address(other)), other


def test_a_slash_written_encoded_is_no_separator() -> None:
    # A server that routes on the path as sent would read shared%2F..%2F
    # as one segment below shared/ that leads out of it.
    for url in (
        "https://files.example.org/shared%2F..%2Fother/a.pdf",
        "https://files.example.org/shared/a%2fb.pdf",
    ):
        with pytest.raises(ValueError, match="written encoded"):
            addresses.fetch_address(url)


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        ("https://files.example.org/a\x7fb", "blank or control"),
        ("https://files.example.org:0/a", "port 0"),
        ("https://files.example.org/a/..;/b", "segment"),
        ("https://files.example.org/a/..;x=1/b", "segment"),
        ("https://files.example.org/a/.;x/b", "segment"),
        ("https://files.example.org/a/;x/b", "segment"),
        ("https://files.example.org/a/%2e%2e%3b/b", "segment"),
        ("https://files.example.org/a/%c0%ae%c0%ae/b", "no UTF-8"),
    ],
)
def test_an_address_another_server_could_read_otherwise(value: str, rule: str) -> None:
    with pytest.raises(ValueError, match=rule) as caught:
        addresses.fetch_address(value)
    assert "files.example.org" not in str(caught.value)


def test_a_parameter_of_a_named_segment_is_taken() -> None:
    found = addresses.fetch_address("https://files.example.org/a/b;v=1/c")
    assert found.path == ("a", "b;v=1", "c")


def _ascii(host: str) -> str | None:
    """Stands in for the rule of each program, which writes IDNA 2008."""
    known = {"straße.example": "xn--strae-oqa.example"}
    return known.get(host.lower(), host.lower() if host.isascii() else None)


@pytest.mark.parametrize(
    ("one", "other", "alike"),
    [
        ("https://mcp.example.org/mcp", "HTTPS://MCP.example.org/mcp/", True),
        ("https://mcp.example.org/mcp", "https://mcp.example.org:443/mcp", True),
        ("http://127.0.0.1:80/mcp", "http://127.0.0.1/mcp", True),
        ("https://straße.example/mcp", "https://xn--strae-oqa.example/mcp", True),
        ("https://straße.example/mcp", "https://strasse.example/mcp", False),
        ("https://mcp.example.org/mcp", "https://mcp.example.org:8443/mcp", False),
        ("https://mcp.example.org/mcp", "http://mcp.example.org/mcp", False),
        ("https://mcp.example.org/mcp", "https://mcp.example.org/MCP", False),
        ("https://[::1]:443/mcp", "https://[::1]/mcp", True),
        ("https://mcp.example.org/?a=1", "https://mcp.example.org/?a=2", False),
        ("https://[::1/x", "https://[::1/x", True),
        # No address of a resource: compared as it is written.
        ("https://u@mcp.example.org/mcp", "https://mcp.example.org/mcp", False),
        ("https://mcp.example.org/mcp#a", "https://mcp.example.org/mcp", False),
        ("https://mcp.example.org/mcp#", "https://mcp.example.org/mcp", False),
        ("https://u@MCP.example.org/mcp", "https://u@mcp.example.org/mcp", False),
    ],
)
def test_two_addresses_of_one_resource(one: str, other: str, alike: bool) -> None:
    found = addresses.as_compared(one, _ascii) == addresses.as_compared(other, _ascii)
    assert found is alike
