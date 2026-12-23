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


ODD = "p@ss w\u00f6rd!'x\"\\#/+"  # pragma: allowlist secret


@pytest.mark.parametrize(
    "written",
    [
        # As httpx writes the user part of a URL, and SQLAlchemy a URL whose
        # password is shown.
        "p%40ss%20w%C3%B6rd!'x%22%5C%23%2F+",
        "p%40ss w%C3%B6rd%21'x%22%5C%23%2F%2B",
        quote(ODD, safe="").lower(),
        quote_plus(ODD),
        "p%40ss+w\u00f6rd!'x\"\\#/+",
    ],
)
def test_a_secret_is_masked_however_a_url_encodes_it(written: str) -> None:
    redact.note(ODD)
    assert redact.redact(f"the user me with {written} at h") == (
        "the user me with *** at h"
    )


@pytest.mark.parametrize(
    ("char", "written"),
    [
        ("~", "%7E"),
        ("~", "%7e"),
        (".", "%2E"),
        ("-", "%2D"),
        ("_", "%5F"),
        ("a", "%61"),
    ],
)
def test_a_character_a_url_needs_not_encode_is_masked_encoded(
    char: str, written: str
) -> None:
    """Java, PHP and .NET write ``~`` as ``%7E``."""
    secret = "INV~nt.d-s_cr~t/a"  # pragma: allowlist secret
    redact.note(secret)
    text = f"client_secret={secret.replace(char, written)}&x=100%25"
    assert redact.redact(text) == "client_secret=***&x=100%25"


def test_a_text_with_encoded_characters_and_no_secret_stays() -> None:
    redact.note("INV~nt.d-s_cr~t")
    text = "path=%2Fa%7Eb&why=INV%7Ent.d"
    assert redact.redact(text) == text


def test_a_secret_is_masked_in_json_that_escapes_the_slash() -> None:
    """As PHP writes JSON by default."""
    redact.note("1//0gINVENTED/refresh+token")
    text = r'{"refresh_token": "1\/\/0gINVENTED\/refresh+token"}'
    assert redact.redact(text) == '{"refresh_token": "***"}'


def test_the_longest_encoded_secret_goes_first() -> None:
    redact.note("inner@part")
    redact.note("outer-inner@part-end")
    assert redact.redact("a outer-inner%40part-end b") == "a *** b"


def test_a_secret_of_letters_alone_costs_one_form() -> None:
    redact.forget()
    redact.note("only-Letters_and.digits~123")
    redact.redact("x")
    assert redact._forms == (["only-Letters_and.digits~123"],) * 2
