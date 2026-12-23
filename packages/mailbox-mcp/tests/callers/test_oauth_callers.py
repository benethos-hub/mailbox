"""The program oauth lets in only the token a connected app got for this
instance, and pass-through only an API token: what /v1/me names decides,
and a token not let in is refused as one the service refused."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from benethos_mailbox_client.models import Me, MeConnection
from benethos_mailbox_mcp import __version__
from benethos_mailbox_mcp.callers import Callers, TokenRefusedError, Way

from ..callers_helpers import ALICE, Service
from ..rights_helpers import ME

PUBLIC = "https://mcp.example.org/mcp"
APP = "token-of-an-app"  # pragma: allowlist secret
OTHER = "token-of-an-app-for-another-instance"  # pragma: allowlist secret
API = "mbx_token-of-alice"  # pragma: allowlist secret
OLDER = (
    "mailbox-service named no connection for a token it took: the oauth "
    f"program needs mailbox-service {__version__} or newer"
)


def _offer(operations: set[str] | None) -> tuple[str, ...]:
    return ("server_status", *sorted(operations or ()))


def _connection(*resources: str) -> dict[str, Any]:
    return {"app_id": "app-1", "app_name": "Reader", "resources": list(resources)}


@pytest.fixture
def answering() -> Service:
    found = Service()
    found.answers[APP] = (
        200,
        {**ME, "user_id": "usr_alice", "connection": _connection(f"{PUBLIC}/")},
    )
    found.answers[OTHER] = (
        200,
        {
            **ME,
            "user_id": "usr_alice",
            "connection": _connection("https://other.example.org/mcp"),
        },
    )
    found.answers[API] = (200, {**ME, "user_id": "usr_alice"})
    return found


def _callers(answering: Service, way: Way) -> Callers:
    return Callers(answering.connect, _offer, 60, way=way)


async def test_a_connection_made_for_this_instance_comes_in(
    answering: Service,
) -> None:
    store = _callers(answering, Way(PUBLIC))
    caller = await store.ask(APP)
    assert caller.user_id == "usr_alice"
    assert store.known(APP) is caller


@pytest.mark.parametrize("token", [OTHER, API])
async def test_any_other_token_is_refused_in_the_way_oauth(
    answering: Service, token: str
) -> None:
    store = _callers(answering, Way(PUBLIC))
    with pytest.raises(TokenRefusedError):
        await store.ask(token)
    assert len(store) == 0
    assert answering.closed == 1
    # Remembered: the door answers its next request without asking.
    assert store.refused(token)


async def test_a_connected_app_is_refused_in_pass_through(
    answering: Service,
) -> None:
    store = _callers(answering, Way())
    with pytest.raises(TokenRefusedError):
        await store.ask(APP)
    assert store.refused(APP)
    assert (await store.ask(API)).user_id == "usr_alice"


async def test_a_service_that_names_no_connection_lets_nobody_in(
    answering: Service, caplog: pytest.LogCaptureFixture
) -> None:
    # A service older than this way takes the app's token and names no
    # connection in /v1/me.
    answering.answers[APP] = (200, {**ME, "user_id": "usr_alice"})
    answering.answers[ALICE] = (200, {**ME, "user_id": "usr_alice"})
    store = _callers(answering, Way(PUBLIC))
    caplog.set_level(logging.INFO, logger="benethos_mailbox_mcp")
    for token in (APP, ALICE):
        with pytest.raises(TokenRefusedError):
            await store.ask(token)
    older = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert older == [
        OLDER,
        "refused a token (HTTP 401): the service named no connection for it",
        "refused a token (HTTP 401): the service named no connection for it",
    ]
    lines = "\n".join(r.getMessage() for r in caplog.records)
    assert APP not in lines
    assert ALICE not in lines


@pytest.mark.parametrize(
    ("version", "older"),
    [("0.18.1", True), ("0.19.0", False), ("1.0.0", False), (__version__, False)],
)
async def test_an_api_token_names_an_older_service_by_its_version(
    answering: Service, caplog: pytest.LogCaptureFixture, version: str, older: bool
) -> None:
    """No service names a connection for an API token, so the version
    says whether this one knows connected apps. It is said once."""
    answering.version = version
    second = f"{API}-of-bob"
    answering.answers[second] = answering.answers[API]
    store = _callers(answering, Way(PUBLIC))
    caplog.set_level(logging.INFO, logger="benethos_mailbox_mcp")
    for token in (API, second):
        with pytest.raises(TokenRefusedError):
            await store.ask(token)
    refused = "refused a token (HTTP 401): an API token, in the oauth program"
    said = [(r.levelno, r.getMessage()) for r in caplog.records]
    warned = [(logging.WARNING, OLDER)] if older else []
    assert said == [*warned, *[(logging.WARNING, refused)] * 2]
    assert [path for _, path in answering.calls].count("/v1/health") == 1


async def test_a_connection_ended_later_is_refused_when_asked_again(
    answering: Service,
) -> None:
    store = _callers(answering, Way(PUBLIC))
    caller = await store.ask(APP)
    # The connection now names another instance only.
    answering.answers[APP] = answering.answers[OTHER]
    store.every = 0
    with pytest.raises(TokenRefusedError):
        await store.ask(APP)
    assert caller.client is None
    assert store.refused(APP)


@pytest.mark.parametrize(
    ("resource", "held", "taken"),
    [
        (PUBLIC, f"{PUBLIC}/", True),
        (f"{PUBLIC}/", PUBLIC, True),
        (PUBLIC, "https://mcp.example.org/", False),
        (PUBLIC, "https://mcp.example.org/mcp/other", False),
        (PUBLIC, "https://Mcp.Example.org/mcp", True),
        (PUBLIC, "https://mcp.example.org:443/mcp/", True),
        ("HTTPS://MCP.example.org:443/mcp", PUBLIC, True),
        ("https://MCP.example.org/mcp", "https://mcp.example.org:443/mcp", True),
        ("https://straße.example/mcp", "https://xn--strae-oqa.example/mcp", True),
        ("https://straße.example/mcp", "https://strasse.example/mcp", False),
        (PUBLIC, "https://mcp.example.org/MCP", False),
        (PUBLIC, "https://mcp.example.org:8443/mcp", False),
        (PUBLIC, "http://mcp.example.org/mcp", False),
    ],
)
def test_the_address_is_compared_as_the_service_compares_it(
    resource: str, held: str, taken: bool
) -> None:
    me = Me("usr_alice", "Alice", [], frozenset(), MeConnection("app-1", "R", (held,)))
    assert (Way(resource).refuses(me, api_token=False) is None) is taken
