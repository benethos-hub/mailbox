"""A command of the agents as a process of a live check: its environment
without a setting of the shell, the command line that starts it on the
settings file of the check, and the cockpit started until a block ends."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from benethos_mailbox_agents.settings import PREFIX

# How long the cockpit may take to answer.
START_SECONDS = 30


def clean_environment(**values: str) -> dict[str, str]:
    """The environment of this process without a setting of the agents,
    and ``values`` as the settings they name, ``data_dir`` as
    ``MAILBOX_AGENTS_DATA_DIR``."""
    found = {k: v for k, v in os.environ.items() if not k.upper().startswith(PREFIX)}
    found.update({f"{PREFIX}{name.upper()}": value for name, value in values.items()})
    return found


def agents_command(env_file: Path, *args: str) -> list[str]:
    """The command line of the agents with ``args``, on ``env_file``."""
    return [sys.executable, "-m", "benethos_mailbox_agents", "--env-file"] + [
        str(env_file),
        *args,
    ]


@contextmanager
def cockpit_process(
    env_file: Path, folder: Path, secret: str, **values: str
) -> Iterator[str]:
    """The command cockpit as a process on ``env_file``, until the block
    ends, its secret written into ``folder`` and ``values`` its settings,
    ``data_dir`` among them. Answers its address. Fails the check when
    the cockpit ends before it answers."""
    # Here, not at the top: the suite of the agents imports this package
    # where the mailbox service, which common.processes needs, is missing.
    from common.processes import free_port

    port = free_port()
    secret_file = folder / "cockpit_secret"
    secret_file.write_text(secret, encoding="utf-8")
    process = subprocess.Popen(
        agents_command(env_file, "cockpit"),
        env=clean_environment(
            cockpit_port=str(port), cockpit_secret_file=str(secret_file), **values
        ),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(START_SECONDS * 10):
            try:
                httpx.get(f"{url}/login", timeout=1)
                break
            except httpx.TransportError:
                if process.poll() is not None:
                    said = process.stderr.read() if process.stderr else ""
                    raise AssertionError(f"the cockpit ended: {said}") from None
                time.sleep(0.1)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)
