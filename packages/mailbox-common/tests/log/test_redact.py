"""Secrets noted once are masked in every text."""

from __future__ import annotations

import json
from urllib.parse import quote, quote_plus

import pytest

from benethos_mailbox_common.log import redact

PASSWORD = "hunter2-but-longer"  # pragma: allowlist secret


def test_a_noted_secret_is_masked() -> None:
    redact.note(PASSWORD)
    assert redact.redact(f"LOGIN me {PASSWORD} refused") == "LOGIN me *** refused"


def test_a_short_value_is_not_masked() -> None:
    """A password "abc" would hide every "abc" of the log."""
    redact.note("abc")
    assert redact.redact("abc def") == "abc def"


def test_the_longest_secret_goes_first() -> None:
    redact.note("token-part")
    redact.note("token-part-and-more")
    assert redact.redact("got token-part-and-more") == "got ***"


def test_only_the_newest_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(redact, "KEPT", 2)
    for secret in ("first-secret", "second-secret", "third-secret"):
        redact.note(secret)
    assert redact.redact("first-secret third-secret") == "first-secret ***"


def test_a_forgotten_secret_is_no_longer_masked() -> None:
    redact.note("forget-me-please")
    redact.forget()
    assert redact.redact("forget-me-please") == "forget-me-please"


def test_a_secret_is_masked_as_a_url_json_and_python_write_it() -> None:
    secret = "p\u00e4ss w/\\ord\"'&"  # pragma: allowlist secret
    redact.note(secret)
    for written in (
        repr(secret),
        str([secret]),
        json.dumps({"p": secret}),
        json.dumps({"p": secret}, ensure_ascii=False),
        f"https://x.example/?p={quote(secret, safe='')}",
        f"https://x.example/{quote(secret)}",
        f"p={quote_plus(secret)}",
    ):
        assert "ord" not in redact.redact(written), written


def test_a_secret_no_encoding_writes_is_noted() -> None:
    redact.note("lone-\ud800-surrogate")
    assert redact.redact("a lone-\ud800-surrogate") == "a ***"


def test_a_secret_noted_again_is_the_newest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(redact, "KEPT", 2)
    for secret in ("first-secret", "second-secret", "first-secret", "third-secret"):
        redact.note(secret)
    said = redact.redact("first-secret second-secret third-secret")
    assert said == "*** second-secret ***"
