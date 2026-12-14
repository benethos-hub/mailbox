"""The command cockpit: only with its secret, on its port."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import re
import socket
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from benethos_mailbox_agents.cli import build_parser, commands, main, session
from benethos_mailbox_agents.cockpit import security
from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.cockpit.server import serve
from benethos_mailbox_agents.errors import MailboxRefusedError
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.settings import PREFIX, load_settings
from benethos_mailbox_agents.store import instances as sources

from ..agents_fake import FakeService
from ..clocks import Clock

SECRET = "cockpit-secret-value"  # pragma: allowlist secret


def test_the_command_is_in_the_parser() -> None:
    assert build_parser().parse_args(["cockpit"]).command == "cockpit"


def test_without_its_secret_the_cockpit_does_not_start(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["cockpit"]) == 2

    assert f"{PREFIX}COCKPIT_SECRET is not set" in capsys.readouterr().err


def test_a_port_taken_is_a_configuration_to_correct(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv(f"{PREFIX}COCKPIT_SECRET", SECRET)
    monkeypatch.setenv(f"{PREFIX}DATA_DIR", str(tmp_path))
    with socket.socket() as taken:
        if sys.platform == "win32":
            taken.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port: int = taken.getsockname()[1]
        monkeypatch.setenv(f"{PREFIX}COCKPIT_PORT", str(port))

        assert main(["cockpit"]) == 2

    err = capsys.readouterr().err
    assert f"cannot be served on port {port}: correct {PREFIX}COCKPIT_PORT" in err
    assert SECRET not in err


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


async def test_the_cockpit_serves_its_pages_and_says_so(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    port = _free_port()
    app = make_app(Cockpit(tmp_path, SECRET, None, Clock()))
    task = asyncio.create_task(serve(app, "127.0.0.1", port, named=False))
    answer: httpx.Response | None = None
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(250):
                with contextlib.suppress(httpx.ConnectError):
                    answer = await client.get(f"http://127.0.0.1:{port}/login")
                    break
                await asyncio.sleep(0.02)
        assert answer is not None
        assert answer.status_code == 200
        assert "Sign in to the cockpit" in answer.text
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    assert f"cockpit began serving its pages on port {port}: ids only" in caplog.text
    with socket.socket() as again:
        again.bind(("127.0.0.1", port))
    assert SECRET not in caplog.text


async def test_a_forwarded_address_is_not_believed(tmp_path: Path) -> None:
    # The cockpit serves on 127.0.0.1, where uvicorn would believe
    # X-Forwarded-For: a local caller must not dodge the throttle by it.
    port = _free_port()
    app = make_app(Cockpit(tmp_path, SECRET, None, Clock()))
    task = asyncio.create_task(serve(app, "127.0.0.1", port, named=False))
    base = f"http://127.0.0.1:{port}"
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(250):
                with contextlib.suppress(httpx.ConnectError):
                    await client.get(f"{base}/login")
                    break
                await asyncio.sleep(0.02)
            answers = []
            for number in range(security.LIMIT + 1):
                page = await client.get(f"{base}/login")
                nonce = re.search(r'name="nonce" value="([^"]+)"', page.text)
                assert nonce is not None
                answer = await client.post(
                    f"{base}/login",
                    data={"secret": "wrong", "nonce": nonce[1]},
                    headers={"X-Forwarded-For": f"192.0.2.{number + 1}"},
                )
                answers.append(answer.status_code)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    assert answers[: security.LIMIT] == [303] * security.LIMIT
    assert answers[-1] == 429


def test_a_database_on_a_server_goes_before_a_file_of_its_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # After storage move the file stays: the database the agent now
    # writes is the one its name shows.
    password = tmp_path / "cockpit_password"
    password.write_text("a password", encoding="utf-8")
    monkeypatch.setenv(f"{PREFIX}COCKPIT_SECRET", SECRET)
    monkeypatch.setenv(f"{PREFIX}DATA_DIR", str(tmp_path))
    monkeypatch.setenv(
        f"{PREFIX}COCKPIT_DATABASE_URLS",
        "postgresql://agents_cockpit@db.example.test/postgres",
    )
    monkeypatch.setenv(f"{PREFIX}COCKPIT_DATABASE_PASSWORD_FILE", str(password))
    served: list[Cockpit] = []

    async def caught(application: Any, host: str, port: int, *, named: bool) -> None:
        served.append(application.state.cockpit)

    monkeypatch.setattr(commands, "serve", caught)

    assert main(["cockpit"]) == 0

    kinds = [type(place) for place in served[0].places]
    assert kinds == [sources.Servers, sources.Files]


def test_the_cockpit_takes_the_mailbox_service_for_the_browser(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(f"{PREFIX}COCKPIT_SECRET", SECRET)
    monkeypatch.setenv(f"{PREFIX}DATA_DIR", str(tmp_path))
    monkeypatch.setenv(
        f"{PREFIX}COCKPIT_SERVICE_UI_URL", "https://mailbox.example.org/"
    )
    served: list[Cockpit] = []

    async def caught(application: Any, host: str, port: int, *, named: bool) -> None:
        served.append(application.state.cockpit)

    monkeypatch.setattr(commands, "serve", caught)

    assert main(["cockpit"]) == 0

    assert served[0].service_ui == "https://mailbox.example.org"


def test_ctrl_c_ends_the_cockpit_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # uvicorn raises the interrupt again once it has shut down.
    monkeypatch.setenv(f"{PREFIX}COCKPIT_SECRET", SECRET)
    monkeypatch.setenv(f"{PREFIX}DATA_DIR", str(tmp_path))

    async def interrupted(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(commands, "serve", interrupted)

    assert main(["cockpit"]) == 0
    assert "Traceback" not in capsys.readouterr().err


async def test_a_refused_token_is_read_anew_from_its_file(
    service: FakeService, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    token = tmp_path / "service_token"
    token.write_text("old-token-value", "utf-8")
    monkeypatch.setenv(f"{PREFIX}SERVICE_URL", "https://mailbox.example.test")
    monkeypatch.setenv(f"{PREFIX}SERVICE_TOKEN_FILE", str(token))
    sent: list[str] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/health":
            return service.handle(request)
        sent.append(request.headers["authorization"])
        return httpx.Response(
            401, json={"error": {"code": "unauthorized", "message": "no"}}
        )

    monkeypatch.setitem(session.TRANSPORTS, "service", httpx.MockTransport(refuse))
    args = argparse.Namespace(env_file=None)
    kept = commands.kept_mailbox(args, load_settings())
    assert kept is not None
    ref = MessageRef(account_id="acc1", message_id="m1")
    with pytest.raises(MailboxRefusedError):
        await kept.headline(ref)
    token.write_text("new-token-value", "utf-8")
    with pytest.raises(MailboxRefusedError):
        await kept.headline(ref)
    await kept.aclose()
    assert sent == ["Bearer old-token-value", "Bearer new-token-value"]
