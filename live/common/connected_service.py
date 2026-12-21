"""A service of a check's own with connected apps set up, against the
test authorization server and a role of its own on the test database,
and its person signed in to the UI with a password and a code of an
authenticator app, as the service asks before it connects an app.

The service runs on ``PORT`` of ``authorization_server``, where the
test authorization server sends browsers. No code or key is printed."""

from __future__ import annotations

import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from benethos_mailbox_service.data.secrets import totp

from .admin import csrf_of, ui_sign_in
from .authorization_server import ADMIN, PORT, SERVICE
from .page import field, shown_once
from .processes import program, run_dir, service_env, started


def connected_service(
    folder: Path, url: str, password: Path, resources: list[str]
) -> subprocess.Popen[bytes]:
    """The service in a process of its own, its keys made, until it
    answers. ``resources``: the addresses whose tokens it takes."""
    env = service_settings(folder, url, password, resources)
    command = program("benethos-mailbox-service")
    subprocess.run(
        [command, "keys", "init"],
        env=env,
        cwd=run_dir(env),
        check=True,
        capture_output=True,
    )
    process = subprocess.Popen(
        [command, "serve"],
        env=env,
        cwd=run_dir(env),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    started(process, f"{SERVICE}/health", "the service")
    return process


def service_settings(
    folder: Path, url: str, password: Path, resources: list[str]
) -> dict[str, str]:
    listed = ", ".join(f'"{r}"' for r in resources)
    return {
        **service_env(str(folder), PORT),
        "MAILBOX_SERVICE_STORAGE": "postgres",
        "MAILBOX_SERVICE_DATABASE_URL": url,
        "MAILBOX_SERVICE_DATABASE_PASSWORD_FILE": str(password),
        "MAILBOX_SERVICE_PUBLIC_URL": SERVICE,
        "MAILBOX_SERVICE_CONNECT_SERVER": "hydra",
        "MAILBOX_SERVICE_CONNECT_ADMIN_URL": ADMIN,
        "MAILBOX_SERVICE_CONNECT_RESOURCES": f"[{listed}]",
        "MAILBOX_SERVICE_CONNECT_LOOPBACK": "true",
    }


def now_code(secret: bytes, after: int | None = None) -> tuple[str, int]:
    """The code of now, waiting for the next step after ``after``."""
    while True:
        step = totp.step_of(datetime.now(UTC))
        if after is None or step > after:
            return totp.code(secret, step), step
        time.sleep(1)


def next_code(secret: bytes) -> str:
    """A code of the step after the current one, which no code typed
    before can have taken."""
    code, _ = now_code(secret, totp.step_of(datetime.now(UTC)))
    return code


def add_authenticator(browser: httpx.Client, password: str) -> tuple[bytes, int]:
    """An authenticator app on the page Second factor, as a person adds
    one: its key read off the page, the first code typed."""
    page = browser.get("/ui/second-factor")
    browser.post(
        "/ui/second-factor/totp/begin",
        data={"csrf_token": csrf_of(page.text), "name": "Phone", "password": password},
    )
    shown = browser.get("/ui/second-factor").text
    key = shown_once(shown)
    if key is None:
        sys.exit("connect: no key of an authenticator app on the page")
    secret = totp.from_base32(key.replace(" ", ""))
    code, step = now_code(secret)
    browser.post(
        "/ui/second-factor/totp/confirm",
        data={"csrf_token": csrf_of(shown), "code": code},
    )
    return secret, step


def signed_in_with_code(
    name: str, password: str, secret: bytes, after: int
) -> tuple[httpx.Client, bool]:
    """A new browser signed in with the password and a code of a step
    after ``after``, since a code counts once."""
    browser = httpx.Client(base_url=SERVICE, timeout=60, follow_redirects=True)
    asked = ui_sign_in(browser, name, password)
    code, _ = now_code(secret, after)
    done = browser.post(
        "/ui/login/code",
        data={"code": code, "nonce": field(asked.text, "nonce") or ""},
    )
    return browser, done.url.path == "/ui"
