"""The address of a database server in a setting: what is wrong with one
is said by its rule, never by what was given."""

from __future__ import annotations

import pytest

from benethos_mailbox_common.storage.server_url import URL_FORM, url_problem


@pytest.mark.parametrize(
    "url",
    [
        # urlsplit names the host of an address it refuses, password and all.
        "postgresql://r:se\uff1acret@db.example.org/x",  # pragma: allowlist secret
        "postgresql://r@[::1/x",
        "https://r@db.example.org/x",
    ],
)
def test_an_address_that_cannot_be_read_is_not_repeated(url: str) -> None:
    said = url_problem(url, "MY_URL")
    assert said == f"MY_URL must have the form {URL_FORM}"


def test_an_address_in_its_form_has_no_problem() -> None:
    assert url_problem("postgresql://mailbox@db.example.org:5432/mailbox") is None
