"""A client of the mailbox service opened: what it trusts, which address
it takes, and a service that cannot be reached or answers no JSON of the
API."""

from __future__ import annotations

import ssl

import httpx
import pytest

from benethos_mailbox_agents.errors import (
    ConfigError,
    MailboxRefusedError,
    MailboxUnavailableError,
)
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.sources.mailbox import Mailbox, connect
from benethos_mailbox_agents.sources.mailbox import connecting as sources

from ..agents_fake import ACCOUNT

REF = MessageRef(account_id=ACCOUNT, message_id="m1")

# Brackets nested deeper than any parser's stack holds: 20 000 raise a
# RecursionError on Windows, not on Linux from Python 3.14.
DEEP = 1_000_000


@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")],
)
async def test_a_service_that_cannot_be_reached_is_unavailable(
    failure: httpx.TransportError,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure

    async with connect(
        "https://mailbox.example.test",
        "token-value",
        transport=httpx.MockTransport(handler),
    ) as mailbox:
        with pytest.raises(MailboxUnavailableError):
            await mailbox.start()


async def test_an_answer_of_the_wrong_shape_is_a_refusal() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    async with connect(
        "https://mailbox.example.test", "token-value", transport=transport
    ) as mailbox:
        with pytest.raises(MailboxRefusedError):
            await mailbox.start()


async def test_the_environment_sets_no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The client gets a transport that reads no proxy, and httpx takes no
    proxy of the environment for a client given a transport."""
    # The suite names no proxy, for every host: not in this test.
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.test:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.test:3128")
    made: list[dict[str, object]] = []
    given: list[object] = []
    real_transport, real_client = httpx.AsyncHTTPTransport, sources.MailboxClient

    def transport(**kwargs: object) -> httpx.AsyncHTTPTransport:
        made.append(kwargs)
        return real_transport(**kwargs)

    def client(**kwargs: object) -> object:
        given.append(kwargs["transport"])
        return real_client(**kwargs)

    monkeypatch.setattr(sources.httpx, "AsyncHTTPTransport", transport)
    monkeypatch.setattr(sources, "MailboxClient", client)

    async with connect("https://mailbox.example.test", "token-value"):
        pass

    assert [kwargs["trust_env"] for kwargs in made] == [False]
    assert len(given) == 1 and isinstance(given[0], real_transport)


async def test_http_to_another_machine_needs_allowing() -> None:
    with pytest.raises(ConfigError, match="mailbox service") as refused:
        async with connect("http://mailbox.example.test", "token-value"):
            pass
    # The settings the agents read, not those of the client.
    assert "MAILBOX_AGENTS_SERVICE_ALLOW_HTTP" in str(refused.value)
    assert " MAILBOX_SERVICE_" not in str(refused.value)

    async with connect(
        "http://mailbox.example.test", "token-value", allow_http=True
    ) as mailbox:
        assert isinstance(mailbox, Mailbox)


async def test_a_ca_of_the_settings_is_what_the_service_is_trusted_by(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given: list[object] = []
    real = httpx.AsyncHTTPTransport

    def transport(**kwargs: object) -> httpx.AsyncHTTPTransport:
        given.append(kwargs["verify"])
        assert kwargs["trust_env"] is False
        return real(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", transport)
    context = ssl.create_default_context()

    async with connect("https://mailbox.example.test", "t", verify=context):
        pass
    async with connect("https://mailbox.example.test", "t"):
        pass

    assert given == [context, True]


async def test_a_body_nested_too_deep_is_a_refusal() -> None:
    """As any answer that is no JSON."""

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"[" * DEEP, headers={"content-type": "application/json"}
        )

    async with connect(
        "https://mailbox.example.test",
        "token-value",
        transport=httpx.MockTransport(handle),
    ) as opened:
        with pytest.raises(MailboxRefusedError):
            await opened.message(REF)
