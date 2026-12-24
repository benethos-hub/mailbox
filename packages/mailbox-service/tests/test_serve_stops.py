"""``serve`` ends by itself at a stop, also while a request waits for a mail
server that says nothing: as a process, since the stop is a signal."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

from benethos_mailbox_service.data.secrets import cipher, encode_recovery

# The service in memory with a user who may do everything, the times of
# its stop short. The token and the port go to stdout, the log to stderr.
CHILD = """
import sys
from benethos_mailbox_service import assembly
from benethos_mailbox_service.cli import main, serve
from benethos_mailbox_service.data.protocols import steps
from benethos_mailbox_service.domain.rights import ADMIN_SERVICE, Access, permissions

serve.FINISH = 1
steps.bounded.__kwdefaults__["grace"] = 0.5
build = assembly.build_services


def built(*args, **kwargs):
    services = build(*args, **kwargs)
    services.vault.initialize()
    caller = Access("usr_test", "test", [], service=ADMIN_SERVICE)
    user = services.users.create_user(
        caller, "test", [], [], service=[permissions.ADMIN]
    )
    print(services.auth.issue_token(user.id, "test").plain, flush=True)
    return services


assembly.build_services = built
sys.exit(main(["serve"]))
"""


def _environment(folder: Path, port: int) -> dict[str, str]:
    empty = folder / "empty.env"
    empty.write_text("", "utf-8")
    kept = {k: v for k, v in os.environ.items() if not k.startswith("MAILBOX_")}
    return {
        **kept,
        "MAILBOX_SERVICE_ENV_FILE": str(empty),
        "MAILBOX_SERVICE_STORAGE": "memory",
        "MAILBOX_SERVICE_KEY_PROVIDER": "env",
        "MAILBOX_SERVICE_MASTER_KEY": encode_recovery(cipher.new_key()),
        "MAILBOX_SERVICE_PORT": str(port),
        "MAILBOX_SERVICE_DISCOVERY_INTERNAL_HOSTS": json.dumps(["127.0.0.1"]),
    }


def _free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as found:
        return int(found.getsockname()[1])


def _up(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=1).status_code == 200
    except httpx.TransportError:
        return False


def _wait_for_the_mail_server(url: str, token: str, port: int) -> None:
    """An account on a server that takes the connection and says nothing.
    The stop of the service ends the request without an answer."""
    account = {
        "provider": "imap",
        "email": "me@example.org",
        "settings": {
            "host": "127.0.0.1",
            "port": port,
            "security": "tls",
            "username": "me",
        },
        "credentials": {"password": "typed"},
    }
    try:
        httpx.post(
            f"{url}/v1/accounts",
            json=account,
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
    except httpx.TransportError:
        return


def test_a_stop_ends_a_request_that_waits(tmp_path: Path) -> None:
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    windows = sys.platform == "win32"
    with (
        socket.create_server(("127.0.0.1", 0)) as silent,
        (tmp_path / "log").open("w+", encoding="utf-8") as log,
        subprocess.Popen(
            [sys.executable, "-c", CHILD],
            env=_environment(tmp_path, port),
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            # Its own group: the signal reaches this process as well else.
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0,
        ) as process,
    ):
        try:
            assert process.stdout is not None
            token = process.stdout.readline().strip()
            until = time.monotonic() + 60
            while not _up(url):
                assert process.poll() is None and time.monotonic() < until
                time.sleep(0.1)
            silent.settimeout(30)
            asking = threading.Thread(
                target=_wait_for_the_mail_server,
                args=(url, token, silent.getsockname()[1]),
                daemon=True,
            )
            asking.start()
            held, _ = silent.accept()
            began = time.monotonic()
            process.send_signal(signal.CTRL_BREAK_EVENT if windows else signal.SIGTERM)
            process.wait(timeout=60)
            took = time.monotonic() - began
            held.close()
        finally:
            process.kill()
        log.seek(0)
        said = log.read()
    # The read alone waits 30 seconds, had the stop waited for the request.
    assert took < 20, said
    assert "system.stopped: the service stopped" in said, said
