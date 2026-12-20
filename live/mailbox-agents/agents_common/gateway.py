"""The gateway of the live setup, LiteLLM, as the checks of A2A use it:
its master key, an agent entered in it, a message of A2A 1.0, the keys
of an answer, and the lines of its container's log. Nothing of a key
and nothing of a log line is printed."""

from __future__ import annotations

import shlex
import subprocess
from typing import Any

import httpx
from common.accounts import ENV_FILE
from common.envfile import read_env_file
from common.test_database import docker_command

from .receiver import card
from .settings import LIVE

__all__ = ["entry", "gateway_lines", "keys", "master", "request"]

SECRETS = LIVE / "secrets"
# The container of the gateway, on the Docker host of the live setup.
CONTAINER = "mailbox-agents-live-gateway-1"


def master() -> dict[str, str]:
    """The master key of the gateway, from secrets/gateway.env."""
    for line in (SECRETS / "gateway.env").read_text("utf-8").splitlines():
        if line.startswith("LITELLM_MASTER_KEY="):
            return {"Authorization": f"Bearer {line.split('=', 1)[1].strip()}"}
    raise SystemExit("no master key in secrets/gateway.env")


def entry(name: str, url: str, token: str) -> dict[str, Any]:
    return {
        "agent_name": name,
        "agent_card_params": card(name, url),
        "litellm_params": {"a2a_protocol_version": "1.0"},
        "static_headers": {"Authorization": f"Bearer {token}"},
    }


def request(message_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    message = {"messageId": message_id, "role": "ROLE_USER", "parts": parts}
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": message},
    }


def keys(answer: httpx.Response) -> list[str]:
    """The keys of a JSON answer, never its values: they may quote what
    the other agent said."""
    try:
        found = answer.json()
    except ValueError:
        return ["no JSON"]
    return sorted(found) if isinstance(found, dict) else [type(found).__name__]


def gateway_lines(since: float) -> list[str]:
    """The lines of the gateway's log since ``since``, in seconds since
    the epoch, read through the command of Docker that ``LIVE_DOCKER``
    names, in this process or in ``live/.env``, else ``docker``. An
    OSError when they cannot be read here."""
    env = read_env_file(ENV_FILE) if ENV_FILE.exists() else {}
    command = [*shlex.split(docker_command(env)), "logs"]
    command += ["--since", str(int(since)), CONTAINER]
    try:
        done = subprocess.run(command, capture_output=True, timeout=60, check=True)
    except subprocess.SubprocessError as exc:
        raise OSError(type(exc).__name__) from None
    return (done.stdout + done.stderr).decode("utf-8", "replace").splitlines()
