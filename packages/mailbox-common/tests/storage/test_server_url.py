"""The address of a database server in a setting: what is wrong with one
is said by its rule, never by what was given."""

from __future__ import annotations

import pytest

from benethos_mailbox_common.storage.server_url import (
    URL_FORM,
    server_at,
    url_problem,
)


@pytest.mark.parametrize(
    "url",
    [
        # urlsplit names the host of an address it refuses, password and all.
        "postgresql://r:se\uff1acret@db.example.org/x",  # pragma: allowlist secret
        "postgresql://r@[::1/x",
        "https://r@db.example.org/x",
        "postgresql://r@[::1]:x/x",
        "postgresql://r@[::1]:/x",
        "postgresql://r@db.example.org:/x",
    ],
)
def test_an_address_that_cannot_be_read_is_not_repeated(url: str) -> None:
    said = url_problem(url, "MY_URL")
    assert said == f"MY_URL must have the form {URL_FORM}"


def test_an_address_in_its_form_has_no_problem() -> None:
    assert url_problem("postgresql://mailbox@db.example.org:5432/mailbox") is None


@pytest.mark.parametrize("host", ["::1", "2001:db8::1"])
def test_an_address_of_ipv6_needs_no_port(host: str) -> None:
    for written, port in ((f"[{host}]", 5432), (f"[{host}]:6432", 6432)):
        url = f"postgresql://mailbox@{written}/mailbox"
        assert url_problem(url) is None
        found = server_at(url, "")
        assert (found.host, found.port) == (host, port)


def test_port_0_is_refused_by_its_rule() -> None:
    said = url_problem("postgresql://mailbox@db.example.org:0/mailbox", "MY_URL")
    assert said == "the port in MY_URL is 1 to 65535"
