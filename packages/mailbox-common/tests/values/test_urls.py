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
