"""The HTTP transport: bearer guard, host checks, the command line."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import typing
from typing import Any

import pytest
from mcp.server.transport_security import DEFAULT_MAX_REQUEST_BODY_SIZE
from starlette.testclient import TestClient

from benethos_mailbox_client import MailboxClient
from benethos_mailbox_common.values import sizes
from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.callers import store as store_module
from benethos_mailbox_mcp.callers import way as way_module
from benethos_mailbox_mcp.serving import catalogue, guards, server
from benethos_mailbox_mcp.serving import http as http_serving
from benethos_mailbox_mcp.settings import Base
from benethos_mailbox_mcp.tools import compose

from .http_helpers import INITIALIZE, MCP_HEADERS, client_away

TOKEN = "s3cret-token"  # pragma: allowlist secret


# Whether a request got past the guard to the app behind it.
reached: list[bool] = []


async def inner(scope: Any, receive: Any, send: Any) -> None:
    reached.append(True)
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def call(
    headers: list[tuple[bytes, bytes]], scope_type: str = "http"
) -> dict[str, Any]:
    reached.clear()
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    app = guards.bearer_middleware(inner, TOKEN)
    asyncio.run(app({"type": scope_type, "headers": headers}, receive, send))
    start = next((m for m in sent if m["type"] == "http.response.start"), None)
    return {
        "status": start["status"] if start else None,
        "headers": dict(start["headers"]) if start else {},
        "body": b"".join(m.get("body", b"") for m in sent),
        "reached": bool(reached),
    }


# --- the guard ------------------------------------------------------------------------


def test_the_right_token_is_served() -> None:
    answer = call([(b"authorization", f"Bearer {TOKEN}".encode())])
    assert (answer["status"], answer["reached"]) == (200, True)


def test_the_scheme_ignores_case() -> None:
    assert call([(b"authorization", f"bearer {TOKEN}".encode())])["status"] == 200


@pytest.mark.parametrize(
    "value",
    [
        None,
        b"Bearer wrong",
        f"Bearer {TOKEN[:-1]}".encode(),
        f"Bearer {TOKEN}x".encode(),
        f"Basic {TOKEN}".encode(),
        TOKEN.encode(),
    ],
)
def test_anything_else_is_refused_alike(value: bytes | None) -> None:
    answer = call([] if value is None else [(b"authorization", value)])
    assert answer["status"] == 401
    assert answer["reached"] is False
    assert answer["headers"][b"www-authenticate"] == b"Bearer"
    assert json.loads(answer["body"])["error"]["code"] == "unauthorized"


def test_lifespan_passes() -> None:
    assert call([], scope_type="lifespan")["reached"] is True


def test_a_websocket_is_closed_unseen() -> None:
    answer = call([(b"authorization", f"Bearer {TOKEN}".encode())], "websocket")
    assert answer["reached"] is False


# --- host checks ----------------------------------------------------------------------


def test_a_loopback_bind_admits_loopback_names() -> None:
    security = guards.transport_security("127.0.0.1", [], [])
    assert security.enable_dns_rebinding_protection
    assert "localhost:*" in (security.allowed_hosts or [])


def test_an_explicit_list_wins() -> None:
    security = guards.transport_security("0.0.0.0", ["mcp.example.org:443"], [])
    assert security.allowed_hosts == ["mcp.example.org:443"]
    assert security.allowed_origins == [
        "http://mcp.example.org:443",
        "https://mcp.example.org:443",
    ]


def test_origins_alone_admit_their_hosts() -> None:
    security = guards.transport_security(
        "0.0.0.0", [], ["https://mcp.example.org", "http://box.local:8000"]
    )
    assert security.allowed_hosts == ["mcp.example.org", "box.local:8000"]
    assert security.allowed_origins == [
        "https://mcp.example.org",
        "http://box.local:8000",
    ]


@pytest.mark.parametrize(
    ("origin", "hosts"),
    [
        ("https://mcp.example.org", ["mcp.example.org"]),
        ("http://box.local:8000", ["box.local:8000"]),
        ("*://mcp.example.org", []),
        ("mcp.example.org", []),
        ("http://[::1", []),
    ],
)
def test_only_an_http_or_https_origin_names_a_host(
    origin: str, hosts: list[str]
) -> None:
    assert guards.hosts_of([], [origin]) == hosts


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_origins_that_name_no_host_are_refused_on_every_bind(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    ran = _serving(monkeypatch)
    with pytest.raises(guards.UnguardedError, match="set MAILBOX_MCP_ALLOWED_HOSTS"):
        _serve_open(
            host=host,
            token="bearer",
            allowed_origins=["*://mcp.example.org"],
            catalogue=True,
        )
    assert ran == []


def test_an_open_bind_without_a_list_checks_nothing() -> None:
    security = guards.transport_security("0.0.0.0", [], [])
    assert not security.enable_dns_rebinding_protection


# --- end to end, in process -----------------------------------------------------------


def test_the_app_speaks_mcp_behind_the_guard() -> None:
    app = http_serving.http_app(
        server.build_server([], client_away),
        path="/mcp",
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=TOKEN,
    )
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        refused = client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)
        assert refused.status_code == 401
        served = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {TOKEN}"},
        )
        assert served.status_code == 200
        assert "benethos-mailbox-mcp" in served.text
        # The tool list may change while the server runs.
        assert '"tools":{"listChanged":true}' in served.text.replace(" ", "")


def test_a_foreign_host_is_refused() -> None:
    app = http_serving.http_app(
        server.build_server([], client_away),
        path="/mcp",
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=None,
    )
    with TestClient(app, base_url="http://evil.example:8000") as client:
        answer = client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)
        assert answer.status_code == 421


@pytest.mark.parametrize(
    ("allowed", "host", "status"),
    [
        (["mcp.example.org"], "MCP.EXAMPLE.ORG", 200),
        (["localhost:*"], "localhost:8080", 200),
        (["localhost:*"], "localhost:80a", 421),
    ],
)
def test_a_listed_host_ignores_case_and_a_wildcard_port_is_digits(
    allowed: list[str], host: str, status: int
) -> None:
    app = http_serving.http_app(
        server.build_server([], client_away),
        path="/mcp",
        host="0.0.0.0",
        security=guards.transport_security("0.0.0.0", allowed, []),
        token=None,
    )
    with TestClient(app, base_url="http://x") as client:
        answer = client.post(
            "/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "Host": host}
        )
        assert answer.status_code == status


def _call_with_a_file(size: int) -> dict[str, Any]:
    data = base64.b64encode(b"x" * size).decode()
    arguments = {"account_id": "acc_1", "to": ["b@example.org"], "subject": "s"}
    files = [{"filename": "a.bin", "data": data}]
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "create_draft",
            "arguments": {**arguments, "attachments": files},
        },
    }


def test_over_http_a_call_takes_what_the_description_names() -> None:
    """The limit of the MCP library, which the description of the
    attachments names: 4 MiB a call, about 2.9 MiB of files."""
    described = typing.get_args(compose.Attachments)[1].description
    found = re.search(
        r"Over HTTP a call takes (\d+) MiB, about ([\d.]+) MiB", described
    )
    assert found is not None
    assert int(found[1]) * sizes.MIB == DEFAULT_MAX_REQUEST_BODY_SIZE
    about = float(found[2]) * sizes.MIB
    app = http_serving.http_app(
        server.build_server([], client_away),
        path="/mcp",
        host="127.0.0.1",
        security=guards.transport_security("127.0.0.1", [], []),
        token=None,
    )
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        taken = client.post(
            "/mcp", json=_call_with_a_file(int(about)), headers=MCP_HEADERS
        )
        assert taken.status_code != 413
        refused = client.post(
            "/mcp", json=_call_with_a_file(3 * sizes.MIB), headers=MCP_HEADERS
        )
        assert refused.status_code == 413


# --- the command line -----------------------------------------------------------------


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """``main`` without the service and without binding a port."""
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "tok")
    seen: dict[str, Any] = {}

    async def operations() -> set[str]:
        return {"get_message"}

    def http_app(app_server: Any, **options: Any) -> str:
        seen["app"] = options
        return "app"

    def run_http(app: Any, **options: Any) -> None:
        seen["run"] = options

    class Stdio:
        def run(self, transport: str) -> None:
            seen["stdio"] = transport

    monkeypatch.setattr(server, "allowed_operations", operations)
    monkeypatch.setattr(http_serving, "http_app", http_app)
    monkeypatch.setattr(http_serving, "run_http", run_http)
    real_build = server.build_server
    monkeypatch.setattr(
        server,
        "build_server",
        lambda ops, connect=None, every=0, **_: (
            Stdio() if seen.get("want_stdio") else real_build(ops)
        ),
    )
    for name in (
        "TRANSPORT",
        "HOST",
        "PORT",
        "PATH",
        "ALLOWED_HOSTS",
        "BEARER_TOKEN",
        "LOG_LEVEL",
    ):
        monkeypatch.delenv(f"MAILBOX_MCP_{name}", raising=False)
    return seen


def test_http_from_the_command_line(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(guards.ENV_VAR, TOKEN)
    cli.main(["--transport", "streamable-http", "--port", "9001"])
    assert started["run"] == {"host": "127.0.0.1", "port": 9001, "log_level": "INFO"}
    assert started["app"]["path"] == "/mcp"
    assert started["app"]["token"] == TOKEN


def test_http_from_the_environment(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAILBOX_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MAILBOX_MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("MAILBOX_MCP_PATH", "/mail")
    monkeypatch.setenv("MAILBOX_MCP_ALLOWED_HOSTS", "a.example:443, b.example:443")
    monkeypatch.setenv("MAILBOX_MCP_BEARER_TOKEN", "bearer")
    cli.main([])
    assert started["run"]["host"] == "0.0.0.0"
    assert started["app"]["path"] == "/mail"
    assert started["app"]["security"].allowed_hosts == [
        "a.example:443",
        "b.example:443",
    ]


def test_http_without_a_token_warns(
    started: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        cli.main(["--transport", "streamable-http"])
    assert started["app"]["token"] is None
    assert guards.ENV_VAR in caplog.text


def test_stdio_ignores_a_token(
    started: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    started["want_stdio"] = True
    monkeypatch.setenv(guards.ENV_VAR, TOKEN)
    with caplog.at_level(logging.WARNING):
        cli.main([])
    assert started["stdio"] == "stdio"
    assert "ignored" in caplog.text
    assert "app" not in started


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("TRANSPORT", "carrier-pigeon", "MAILBOX_MCP_TRANSPORT: Input should be"),
        ("LOG_LEVEL", "verbose", "MAILBOX_MCP_LOG_LEVEL: Input should be"),
        ("PORT", "eighty", "MAILBOX_MCP_PORT: Input should be a valid integer"),
    ],
)
def test_a_bad_value_from_the_environment(
    started: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    value: str,
    said: str,
) -> None:
    monkeypatch.setenv(f"MAILBOX_MCP_{name}", value)
    with pytest.raises(SystemExit):
        cli.main([])
    assert said in capsys.readouterr().err
    assert not started


def test_uvicorn_brings_no_log_format_of_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import uvicorn

    made: dict[str, object] = {}

    class Server:
        def __init__(self, config: object) -> None:
            made["log_config"] = getattr(config, "log_config", "missing")

        def run(self) -> None:
            pass

    monkeypatch.setattr(uvicorn, "Server", Server)
    http_serving.run_http(lambda *a: None, host="127.0.0.1", port=1, log_level="INFO")  # type: ignore[arg-type]
    assert made["log_config"] is None


def test_a_proxy_on_this_machine_alone_is_believed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """uvicorn reads a variable without the program's prefix by itself."""
    import uvicorn

    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    believed: list[object] = []

    class Server:
        def __init__(self, config: uvicorn.Config) -> None:
            believed.append(config.forwarded_allow_ips)

        def run(self) -> None:
            pass

    monkeypatch.setattr(uvicorn, "Server", Server)
    http_serving.run_http(lambda *a: None, host="127.0.0.1", port=1, log_level="INFO")  # type: ignore[arg-type]
    assert believed == ["127.0.0.1,::1"]


def _serving(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The hosts ``serve_http`` would run on, with nothing started."""
    ran: list[str] = []
    monkeypatch.setattr(http_serving, "http_app", lambda *_, **__: object())
    monkeypatch.setattr(
        http_serving, "run_http", lambda app, *, host, **_: ran.append(host)
    )
    return ran


def _serve_open(token: str | None = None, **given: Any) -> None:
    http_serving.serve_http(
        catalogue.build_catalogue(transport="streamable-http"),
        Base(**{"host": "0.0.0.0", **given}),
        token=token,
    )


@pytest.mark.parametrize(
    "given", [{}, {"token": "bearer"}, {"allowed_hosts": ["mcp.example.org"]}]
)
def test_an_open_bind_without_its_guard_is_refused(
    monkeypatch: pytest.MonkeyPatch, given: dict[str, Any]
) -> None:
    """The rule holds for every caller of ``serve_http``, not only for
    the command line (review 2026-11-17, finding 26)."""
    ran = _serving(monkeypatch)
    with pytest.raises(guards.UnguardedError, match="MAILBOX_MCP_BEARER_TOKEN and"):
        _serve_open(**given)
    assert ran == []


def test_the_start_line_of_a_door_names_no_api_token(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """In the program oauth the callers bring the tokens of connected apps."""
    _serving(monkeypatch)
    way = way_module.Way("https://mcp.example.org/mcp")
    door = store_module.Callers(
        lambda token: MailboxClient("", token), lambda _: (), 60, way=way
    )
    with caplog.at_level(logging.INFO):
        http_serving.serve_http(
            catalogue.build_catalogue(transport="streamable-http"),
            Base(),
            token=None,
            callers=door,
        )
    assert "Each caller brings a token of its own" in caplog.text
    assert "API token" not in caplog.text


def test_an_open_bind_serves_with_its_guard_or_as_a_catalogue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = _serving(monkeypatch)
    _serve_open(token="bearer", allowed_hosts=["mcp.example.org"])
    _serve_open(catalogue=True)
    assert ran == ["0.0.0.0", "0.0.0.0"]
