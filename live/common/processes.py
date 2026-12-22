"""The service or the MCP server as a process of the script's own: its
environment, its start and its end."""

from __future__ import annotations

import atexit
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import IO

import httpx

from benethos_mailbox_service.data.secrets import cipher, encode_recovery


def program(name: str) -> str:
    """The console script ``name``, which ``uv run`` puts on the path."""
    command = shutil.which(name)
    if command is None:
        sys.exit(f"{name} not found: run this with uv run")
    return command


def new_master_key() -> str:
    """A new master key, as a recovery key, for a service of a check."""
    return encode_recovery(cipher.new_key())


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@cache
def no_settings_file() -> str:
    """An empty settings file, gone when the script ends. A process that is
    named it reads neither the developer's config/ folder nor the one of
    the operating system, such as a token of another program."""
    handle, path = tempfile.mkstemp(prefix="mailbox-live-", suffix=".env")
    os.close(handle)
    atexit.register(Path(path).unlink, missing_ok=True)
    return path


def start(
    command: Sequence[str],
    env: dict[str, str],
    url: str,
    what: str,
    cwd: str | None = None,
) -> subprocess.Popen[bytes]:
    """``command`` as a process, once ``url`` answers. Its log goes to a
    file nobody has to read, as a full pipe would block it, and what it
    said last is shown when it does not start."""
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(
            command, env=env, cwd=cwd, stdout=subprocess.DEVNULL, stderr=log
        )
        started(process, url, what, log)
    return process


def started(
    process: subprocess.Popen[bytes], url: str, what: str, log: IO[bytes]
) -> None:
    """Returns once ``url`` answers, else ends the process and the script
    with the last line of its ``log``."""
    for _ in range(60):
        if process.poll() is not None:
            break
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.TransportError:
            time.sleep(0.5)
    process.terminate()
    process.wait(timeout=10)
    log.seek(0)
    lines = log.read().decode("utf-8", "replace").split("\n")
    last = next((line.strip() for line in reversed(lines) if line.strip()), "no word")
    sys.exit(f"{what} did not start: {last}")


def stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    process.wait(timeout=10)


def service_env(
    data_dir: str, port: int, master_key: str | None = None
) -> dict[str, str]:
    """The environment of a service on ``port`` with SQLite in ``data_dir``,
    the master key in the environment, and no background sync. It names a
    settings file with nothing in it: the settings of the developer's
    config/ folder, such as a public URL or an OAuth app, stay out."""
    return {
        **os.environ,
        "MAILBOX_SERVICE_ENV_FILE": no_settings_file(),
        "MAILBOX_SERVICE_DATA_DIR": str(Path(data_dir).resolve()),
        "MAILBOX_SERVICE_STORAGE": "sqlite",
        "MAILBOX_SERVICE_KEY_PROVIDER": "env",
        "MAILBOX_SERVICE_MASTER_KEY": master_key or new_master_key(),
        "MAILBOX_SERVICE_HOST": "127.0.0.1",
        "MAILBOX_SERVICE_PORT": str(port),
        "MAILBOX_SERVICE_SYNC_INTERVAL": "0",
        "MAILBOX_SERVICE_SYNC_IDLE": "false",
    }


def run_dir(env: dict[str, str]) -> str:
    """Where a service of a script runs: its data directory."""
    folder = Path(env["MAILBOX_SERVICE_DATA_DIR"])
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder)


def start_service(
    env: dict[str, str], url: str, init_keys: bool = True
) -> subprocess.Popen[bytes]:
    """``benethos-mailbox-service serve`` with ``env``, once it answers.
    Without ``init_keys`` its database is there from an earlier run. The
    service reads its settings from it since then, so those of ``env``,
    such as a renewed OAuth app, are taken over into it first."""
    command = program("benethos-mailbox-service")
    first = ["keys", "init"] if init_keys else ["settings", "import", "--overwrite"]
    subprocess.run(
        [command, *first], env=env, cwd=run_dir(env), check=True, capture_output=True
    )
    return start(
        [command, "serve"], env, f"{url}/health", "the service", cwd=run_dir(env)
    )


def mcp_env(settings: dict[str, str], without: Sequence[str] = ()) -> dict[str, str]:
    """The environment of an MCP server with ``settings``, and none of the
    developer's: neither its settings file nor what ``without`` names."""
    return {
        **{name: value for name, value in os.environ.items() if name not in without},
        "MAILBOX_MCP_ENV_FILE": no_settings_file(),
        **settings,
    }
