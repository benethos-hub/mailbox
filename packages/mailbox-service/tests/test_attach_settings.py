"""The addresses the MCP server may fetch a file to attach from: each
held to the rules the MCP server compares a URL by."""

from __future__ import annotations

import pydantic
import pytest

from benethos_mailbox_service.config import Settings


def _settings(*urls: str) -> Settings:
    return Settings(_env_file=None, attach_urls=list(urls))  # type: ignore[call-arg]


def test_none_by_default() -> None:
    assert Settings(_env_file=None).attach_urls == []  # type: ignore[call-arg]


def test_an_address_is_kept_as_written() -> None:
    written = ["https://files.example.org/shared/", "http://[::1]:8080/v1/links/"]
    assert _settings(*written).attach_urls == written


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        ("http://files.example.org/hidden-part/", "http only for 127.0.0.1"),
        ("ftp://files.example.org/hidden-part/", "http or https and names a host"),
        ("https://who@files.example.org/hidden-part/", "names no user"),
        ("https://files.example.org/hidden-part/?q=1", "has no query"),
        ("https://files.example.org/hidden-part/#x", "has no fragment"),
        ("https://files.example.org/hidden-part/../x/", "no empty, . or .. segment"),
        ("https://files.example.org/hidden part/", "no blank"),
    ],
)
def test_a_refused_address_names_the_rule_and_never_the_value(
    value: str, rule: str
) -> None:
    with pytest.raises(pydantic.ValidationError) as caught:
        _settings("https://files.example.org/shared/", value)
    # What the service shows of a refusal: where and why, never the input.
    said = " ".join(f"{error['loc']} {error['msg']}" for error in caught.value.errors())
    assert "attach_urls" in said and rule in said
    assert "hidden" not in said
