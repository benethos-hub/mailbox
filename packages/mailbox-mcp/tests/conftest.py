"""Fixtures for the MCP package. Offline: the REST API is an httpx mock."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import httpx
import pytest

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_common.mail import plaintext
from benethos_mailbox_mcp import tools
from benethos_mailbox_mcp.attach import sources
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.settings import config

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def no_configuration_from_this_machine(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Neither the environment of this machine nor a settings file in the
    repository or in the config folder of the operating system."""
    for name in list(os.environ):
        if name.startswith(("MAILBOX_MCP_", "MAILBOX_SERVICE_")):
            monkeypatch.delenv(name)
    monkeypatch.setattr(config, "ENV_FILE", f"config/{config.APP}/no-such.env")
    system = tmp_path_factory.mktemp("system")
    monkeypatch.setattr(config, "config_folder", lambda: system)


@pytest.fixture(autouse=True)
def no_version_asked_at_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """A start asks the service's version after what the token may do.
    Tests of the start answer the second with a fake and build a client
    for the address of the settings, so the version is asked of no one. A
    test of the version at start puts ``server.service_version`` back."""

    async def unknown() -> None:
        return None

    monkeypatch.setattr(server, "service_version", unknown)


@pytest.fixture
def folder(tmp_path: Path) -> Iterator[Path]:
    """The folder files are read from, allowed for the test."""
    found = (tmp_path / "outgoing").resolve()
    found.mkdir()
    with sources.allowing(sources.Allowed(folders=(found,))):
        yield found


@pytest.fixture
def made() -> list[MailboxClient]:
    """The clients a test made through ``make_client``."""
    return []


@pytest.fixture(autouse=True)
async def no_client_left_behind(made: list[MailboxClient]) -> AsyncIterator[None]:
    """After each test its clients are closed."""
    yield
    for client in made:
        await client.aclose()


@pytest.fixture
async def make_client(
    made: list[MailboxClient],
) -> AsyncIterator[Callable[[Handler], MailboxClient]]:
    """The client the tools of the test call, as they call the one of
    their server (``tools.calling``), answered by the last ``handler`` it
    was made with."""
    handlers: list[Handler] = []
    client = MailboxClient(
        base_url="https://mail.test",
        token="secret",
        transport=httpx.MockTransport(lambda request: handlers[-1](request)),
    )
    made.append(client)

    def make(handler: Handler) -> MailboxClient:
        handlers.append(handler)
        return client

    with tools.calling(client):
        yield make


@pytest.fixture
def no_text_of(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """From the call on, no text can be made of HTML that holds the word
    it is given, as for a mail the reading of HTML fails at."""
    reads = plaintext.from_html

    def fail_at(word: str) -> None:
        def from_html(html: str) -> str:
            if word in html:
                raise plaintext.UnreadableError(
                    "no text can be made of the HTML (KeyError)"
                )
            return reads(html)

        monkeypatch.setattr(plaintext, "from_html", from_html)

    return fail_at


class Call(NamedTuple):
    """One request the tools made: compares with a plain tuple."""

    method: str
    path: str
    params: dict[str, str]
    body: Any


NOTHING = object()


class FakeApi:
    """The REST API behind the tools. Each path in ``routes`` answers with
    its body. Every other request gets ``answer`` with ``status``, ``None``
    as 204, and 404 when no answer was given. Records every call, and the
    Idempotency-Key of each in ``keys``."""

    def __init__(
        self,
        answer: Any = NOTHING,
        status: int = 200,
        routes: dict[str, Any] | None = None,
    ) -> None:
        self.answer, self.status, self.routes = answer, status, routes or {}
        self.calls: list[Call] = []
        self.keys: list[str | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append(
            Call(request.method, request.url.path, dict(request.url.params), body)
        )
        self.keys.append(request.headers.get("idempotency-key"))
        if request.url.path in self.routes:
            return httpx.Response(200, json=self.routes[request.url.path])
        if self.answer is NOTHING:
            return httpx.Response(
                404, json={"error": {"code": "not_found", "message": "no route"}}
            )
        if self.answer is None:
            return httpx.Response(204)
        return httpx.Response(self.status, json=self.answer)

    def posted(self) -> list[tuple[str, Any]]:
        """Path and body of each POST."""
        return [(c.path, c.body) for c in self.calls if c.method == "POST"]


@pytest.fixture
def api(
    make_client: Callable[[Handler], MailboxClient],
) -> Callable[..., FakeApi]:
    """A FakeApi installed for the tools, with FakeApi's arguments."""

    def install(
        answer: Any = NOTHING, status: int = 200, routes: dict[str, Any] | None = None
    ) -> FakeApi:
        fake = FakeApi(answer, status, routes)
        make_client(fake)
        return fake

    return install
