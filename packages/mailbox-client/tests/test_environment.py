"""The address and the token: from the environment or given, checked
before a client is made, and sent with every request."""

from __future__ import annotations

import ssl
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from benethos_mailbox_client import (
    ConfigurationError,
    Environment,
    MailboxClient,
    SyncMailboxClient,
    from_environment,
)
from benethos_mailbox_client.environment import DEFAULT_URL, connection

ACCOUNT = {"id": "acc_1", "provider": "imap", "email": "me@example.com"}
KINDS = [MailboxClient, SyncMailboxClient]


async def test_sends_bearer_and_parses(make_client: Callable) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[ACCOUNT])

    client = make_client(handler)
    assert await client.request("GET", "/v1/accounts") == [ACCOUNT]
    assert seen[0].headers["authorization"] == "Bearer secret"
    assert seen[0].url == "https://mail.test/v1/accounts"


def recording(seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    return httpx.MockTransport(handler)


async def test_url_and_token_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_URL", "https://elsewhere:9/")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    seen: list[httpx.Request] = []
    async with MailboxClient(transport=recording(seen)) as client:
        await client.request("GET", "/v1/accounts")
    with SyncMailboxClient(transport=recording(seen)) as sync:
        sync.request("GET", "/v1/accounts")
    for request in seen:
        assert request.url == "https://elsewhere:9/v1/accounts"
        assert request.headers["authorization"] == "Bearer tok"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080",
        "http://127.0.0.2",
        "http://localhost:8080",
        "http://[::1]:8080",
        "https://mail.example.org",
    ],
)
def test_urls_that_keep_the_token_safe(kind: type, url: str) -> None:
    kind(base_url=url, token="tok", allow_http=False)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "url",
    ["http://mailbox-service:8080", "http://10.0.0.5", "http://mail.example.org"],
)
def test_http_to_another_machine_needs_to_be_allowed(
    monkeypatch: pytest.MonkeyPatch, kind: type, url: str
) -> None:
    with pytest.raises(ConfigurationError, match="MAILBOX_SERVICE_ALLOW_HTTP=1"):
        kind(base_url=url, token="tok")
    monkeypatch.setenv("MAILBOX_SERVICE_ALLOW_HTTP", "1")
    kind(base_url=url, token="tok")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("url", ["ftp://mail.example.org", "mail.example.org"])
def test_only_http_and_https(kind: type, url: str) -> None:
    with pytest.raises(ConfigurationError, match="http or https"):
        kind(base_url=url, token="tok", allow_http=True)


@pytest.mark.parametrize(
    "url", ["http//user:s3cret@host", "https:user:s3cret@host", "user:s3cret@host"]
)
def test_a_url_of_another_kind_is_not_repeated(url: str) -> None:
    """httpx reads them, but not their password as one."""
    with pytest.raises(ConfigurationError, match="http or https") as refused:
        SyncMailboxClient(base_url=url, token="tok", allow_http=True)
    assert "s3cret" not in str(refused.value)


def test_a_url_that_is_not_one() -> None:
    with pytest.raises(ConfigurationError, match="not a URL"):
        SyncMailboxClient(base_url="http://[::1", token="tok")


async def test_defaults_without_environment() -> None:
    seen: list[httpx.Request] = []
    async with MailboxClient(token="tok", transport=recording(seen)) as client:
        await client.request("GET", "/v1/accounts")
    assert str(seen[0].url).startswith(DEFAULT_URL)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("token", [None, ""])
def test_no_token_names_the_variable(kind: type, token: str | None) -> None:
    with pytest.raises(ConfigurationError, match="MAILBOX_SERVICE_TOKEN is not set"):
        kind(token=token)


def test_the_environment_is_read_at_one_moment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A program that makes clients for a long time reads it once: what
    changes later reaches none of them."""
    monkeypatch.setenv("MAILBOX_SERVICE_URL", "http://mailbox-service:8080/")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    monkeypatch.setenv("MAILBOX_SERVICE_ALLOW_HTTP", " True ")
    found = from_environment()
    assert found == Environment("http://mailbox-service:8080", "tok", True)
    monkeypatch.delenv("MAILBOX_SERVICE_ALLOW_HTTP")
    client = MailboxClient(found.url, found.token, allow_http=found.allow_http)
    assert client.base_url == "http://mailbox-service:8080"


def test_the_token_stays_out_of_the_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok_SECRET")
    found = from_environment()
    assert found.token == "tok_SECRET"
    assert "tok_SECRET" not in repr(found)


def test_the_headers_of_a_connection_stay_out_of_its_repr() -> None:
    found = connection("https://mail.test", "tok_SECRET", None)
    assert found.headers == {"Authorization": "Bearer tok_SECRET"}
    assert "tok_SECRET" not in repr(found)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("url", ["https://u:" + "pw_SECRET@host", "http://u@127.0.0.1"])
def test_a_url_with_a_user_or_password_is_refused(kind: type, url: str) -> None:
    with pytest.raises(ConfigurationError, match="user or password") as caught:
        kind(base_url=url, token="tok")
    assert "pw_SECRET" not in str(caught.value)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "url",
    [
        "https://u:" + "pw_SECRET@host.example.org:abc",
        "https://u:" + "pw_SECRET@host.example.org:443x/",
        "https://u:" + "pw_SECRET@[host.example.org]",
    ],
)
def test_a_url_that_is_none_is_not_repeated(kind: type, url: str) -> None:
    """It may carry a password, and the error reaches a model and its logs."""
    with pytest.raises(ConfigurationError, match="not a URL") as caught:
        kind(base_url=url, token="tok")
    assert "pw_SECRET" not in str(caught.value)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    ("url", "proxied"),
    [("http://127.0.0.1:8080", False), ("https://mail.example.org", True)],
)
def test_a_proxy_of_the_environment_only_over_https(
    kind: type, url: str, proxied: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Over http the token would reach the proxy in clear (review
    2026-11-17, finding 3)."""
    # The suite names no proxy, for every host: not in this test.
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.example:3128")
    client = kind(base_url=url, token="tok")
    assert bool(client._http._mounts) is proxied


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("token", ["mbx_a", " mbx_a ", "mbx_a\r\n", "\tmbx_a\n"])
def test_a_token_pasted_with_a_line_break(kind: type, token: str) -> None:
    client = kind(base_url="https://mail.test", token=token)
    assert client._http.headers["authorization"] == "Bearer mbx_a"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("token", ["mbx_\u00e4", "mbx a", "mbx\na", "mbx\x7fa"])
def test_a_character_no_token_has_is_named_without_the_token(
    kind: type, token: str
) -> None:
    """httpx would refuse the header as if the service were not there."""
    with pytest.raises(ConfigurationError, match="a character no token has") as refused:
        kind(base_url="https://mail.test", token=token)
    assert "mbx" not in str(refused.value)


@pytest.mark.parametrize("kind", KINDS)
def test_a_token_of_blanks_is_none(kind: type) -> None:
    with pytest.raises(ConfigurationError, match="MAILBOX_SERVICE_TOKEN is not set"):
        kind(token=" \n ")


@pytest.mark.parametrize("end", ["?token=s3cret", "#s3cret", "/base?", "/base#"])
def test_a_url_with_a_query_or_fragment_is_not_repeated(end: str) -> None:
    with pytest.raises(ConfigurationError, match="query or fragment") as refused:
        SyncMailboxClient(base_url=f"https://mail.test{end}", token="tok")
    assert "s3cret" not in str(refused.value)


@pytest.mark.parametrize(
    ("url", "proxied"),
    [("HTTPS://mail.test", True), ("HTTP://LOCALHOST:8080", False)],
)
def test_the_scheme_counts_without_its_case(url: str, proxied: bool) -> None:
    assert connection(url, "tok", False).trust_env is proxied


def _context(client: MailboxClient | SyncMailboxClient) -> ssl.SSLContext:
    context = client._http._transport._pool._ssl_context  # type: ignore[union-attr]
    assert isinstance(context, ssl.SSLContext)
    return context


async def test_every_client_holds_the_same_tls_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each context holds the CAs anew, and the MCP server has a client
    per caller. Another file of CAs is another context, and where the
    environment is not trusted it names none."""
    url = "https://mail.test"
    first, second = MailboxClient(url, "one"), MailboxClient(url, "two")
    with SyncMailboxClient(url, "three") as third:
        assert _context(first) is _context(second) is _context(third)
        ours = _context(first)
    # The same roots as httpx takes by itself.
    async with httpx.AsyncClient() as plain:
        own: ssl.SSLContext = plain._transport._pool._ssl_context  # type: ignore[attr-defined]
        assert ours.get_ca_certs(True) == own.get_ca_certs(True)
        assert (ours.verify_mode, ours.check_hostname) == (ssl.CERT_REQUIRED, True)
    named = tmp_path / "ca.pem"
    named.write_text(ssl.DER_cert_to_PEM_cert(ours.get_ca_certs(True)[0]), "utf-8")
    monkeypatch.setenv("SSL_CERT_FILE", str(named))
    fourth = MailboxClient(url, "four")
    here = MailboxClient("http://127.0.0.1:8080", "five")
    assert len(_context(fourth).get_ca_certs()) == 1
    assert len(_context(here).get_ca_certs()) > 1
    for client in (first, second, fourth, here):
        await client.aclose()
