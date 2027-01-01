"""The server over stdio as a process of its own: how it ends."""

from __future__ import annotations

import json
import signal
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

from benethos_mailbox_mcp.serving import stdio

# A server whose one tool raises SIGINT in its own process, so that the
# signal comes while the server waits for the next line, on every system.
SERVER = """
import logging, signal, sys
from mcp.server.mcpserver import MCPServer
from benethos_mailbox_mcp.serving import serve_stdio

logging.basicConfig(level=logging.INFO, stream=sys.stderr)
if "ignored" in sys.argv:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
server = MCPServer("probe")

@server.tool()
def interrupt() -> str:
    signal.raise_signal(signal.SIGINT)
    return "still here"

serve_stdio(server, None)
"""
HELLO = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "probe", "version": "1"},
}
SECONDS = 30


@contextmanager
def _started(*args: str) -> Iterator[subprocess.Popen[str]]:
    """The server, greeted, its stdin open until the test closes it."""
    process = subprocess.Popen(
        [sys.executable, "-c", SERVER, *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        _send(process, {"id": 1, "method": "initialize", "params": HELLO})
        assert process.stdout is not None
        assert json.loads(process.stdout.readline())["id"] == 1
        _send(process, {"method": "notifications/initialized"})
        call = {"name": "interrupt", "arguments": {}}
        _send(process, {"id": 2, "method": "tools/call", "params": call})
        yield process
    finally:
        process.kill()
        process.communicate()


def _send(process: subprocess.Popen[str], message: dict[str, object]) -> None:
    assert process.stdin is not None
    process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    process.stdin.flush()


def test_ctrl_c_ends_the_server_while_its_stdin_is_open() -> None:
    with _started() as process:
        assert process.wait(SECONDS) == stdio.INTERRUPTED
        assert process.stderr is not None
        said = process.stderr.read()
    assert "Stopped by Ctrl+C" in said
    assert "Traceback" not in said


def test_an_ignored_ctrl_c_stays_ignored() -> None:
    with _started("ignored") as process:
        assert process.stdout is not None
        assert "still here" in process.stdout.readline()
        assert process.stdin is not None
        process.stdin.close()
        process.stdin = None
        assert process.wait(SECONDS) == 0


def test_a_handler_of_someone_else_is_kept() -> None:
    def theirs(signum: int, frame: object) -> None: ...

    before = signal.signal(signal.SIGINT, theirs)
    try:
        stdio._end_on_interrupt()
        assert signal.getsignal(signal.SIGINT) is theirs
    finally:
        signal.signal(signal.SIGINT, before)
