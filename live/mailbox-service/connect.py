"""Live check of connected apps, against the test authorization server
and the test database of our own (containers/test-authorization-server/,
containers/test-database/), never against another server.

    uv run python live/mailbox-service/connect.py

A service of its own runs as a process on 127.0.0.1:34480, where the
test authorization server sends browsers, with PostgreSQL in a role of
its own on the test database, gone at the end. No mail account at all:
it sends no mail and reaches no mailbox. Then, as a program and a
person do it:

1. the administrator adds an authenticator app on the page Second
   factor and signs in again with a code,
2. an app registers at the authorization server, starts a sign-in with
   PKCE, the person is signed in by the service and allows the app,
   and the app takes its token,
3. the token reads ``/v1/me``, the connection is listed by REST, it is
   ended, and the token is refused at once,
4. an app that goes back to a host not allowed is refused, and the app
   reads ``access_denied``,
5. a user without a second factor reads what is missing,
6. what the authorization server answers where the service relies on
   it: the fields of a consent, a challenge unknown or used, the pages
   of the connections, ending all of them.

No token, code, challenge or secret is printed. Hydra's state of this
run stays in its database until ``setup.sh`` makes it anew.
"""

from __future__ import annotations

import html
import re
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from common.accounts import read_env
from common.admin import bootstrap, csrf_of, ui_sign_in
from common.processes import program, run_dir, service_env, started
from common.run import Run
from common.test_database import administrator
from service_common.authorization_server import (
    ADMIN,
    PORT,
    PUBLIC,
    SERVICE,
    Way,
    me,
    register,
)
from service_common.test_database import role

from benethos_mailbox_client import SyncMailboxClient
from benethos_mailbox_service.data.secrets import totp

TITLE = "connect live check"
MCP = "https://mcp.example.org/mcp"
BACK = "http://127.0.0.1:34499/callback"
NOT_ALLOWED = "https://not-allowed.example/callback"


def _service(folder: Path, url: str, password: Path) -> subprocess.Popen[bytes]:
    env = _env(folder, url, password)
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


def _env(folder: Path, url: str, password: Path) -> dict[str, str]:
    return {
        **service_env(str(folder), PORT),
        "MAILBOX_SERVICE_STORAGE": "postgres",
        "MAILBOX_SERVICE_DATABASE_URL": url,
        "MAILBOX_SERVICE_DATABASE_PASSWORD_FILE": str(password),
        "MAILBOX_SERVICE_PUBLIC_URL": SERVICE,
        "MAILBOX_SERVICE_CONNECT_SERVER": "hydra",
        "MAILBOX_SERVICE_CONNECT_ADMIN_URL": ADMIN,
        "MAILBOX_SERVICE_CONNECT_RESOURCES": f'["{MCP}"]',
        "MAILBOX_SERVICE_CONNECT_LOOPBACK": "true",
    }


# --- the person: a second factor and a sign-in with a code ---------------


def _now_code(secret: bytes, after: int | None = None) -> tuple[str, int]:
    """The code of now, waiting for the next step after ``after``."""
    while True:
        step = totp.step_of(datetime.now(UTC))
        if after is None or step > after:
            return totp.code(secret, step), step
        time.sleep(1)


def add_authenticator(browser: httpx.Client, password: str) -> tuple[bytes, int]:
    """An authenticator app on the page Second factor, as a person adds
    one: its key read off the page, the first code typed."""
    page = browser.get("/ui/second-factor")
    browser.post(
        "/ui/second-factor/totp/begin",
        data={"csrf_token": csrf_of(page.text), "name": "Phone", "password": password},
    )
    shown = browser.get("/ui/second-factor").text
    key = re.search(r'<code class="secret" id="totp-key">([^<]+)</code>', shown)
    if key is None:
        sys.exit("connect: no key of an authenticator app on the page")
    secret = totp.from_base32(key.group(1).replace(" ", ""))
    code, step = _now_code(secret)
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
    nonce = re.search(r'name="nonce" value="([^"]+)"', asked.text)
    code, _ = _now_code(secret, after)
    done = browser.post(
        "/ui/login/code",
        data={"code": code, "nonce": nonce.group(1) if nonce else ""},
    )
    return browser, done.url.path == "/ui"


# --- the steps ---------------------------------------------------------------


def connects(run: Run, browser: httpx.Client, mailbox: SyncMailboxClient) -> None:
    app = register("Live check app", BACK)
    way = Way(browser, app, BACK)
    at = way.start()
    asked = bool(way.pages) and "Allow" in way.pages[-1]
    run.check("the service asks the person", asked, urlsplit(at).path)
    if not asked:
        return
    challenge = _challenge(way.pages[-1])
    consent = _consent_request(challenge)
    back = way.allow(at)
    query = parse_qs(urlsplit(back).query)
    run.check(
        "the app is sent back with a code and its state",
        back.startswith(BACK) and "code" in query and query.get("state") == [way.state],
    )
    if "code" not in query:
        return
    issued = way.token(back)
    token = str(issued["access_token"])
    run.check(
        "the token is opaque",
        token.count(".") != 2,
        f"type {issued.get('token_type')}, scope {issued.get('scope')}",
    )
    run.check("the token reads /v1/me", me(token) == 200)
    user = mailbox.get_me().user_id
    listed = mailbox.list_connections(user)
    names = [c.app_id for c in listed.items]
    run.check("the connection is listed", app["client_id"] in names)
    found = next(c for c in listed.items if c.app_id == app["client_id"])
    run.check(
        "it names the app and its host",
        found.name == "Live check app"
        and found.hosts == ("127.0.0.1",)
        and found.since is not None,
    )
    print(f"      the token is for {_audience(token)}")
    mailbox.end_connection(user, app["client_id"])
    run.check("the ended token is refused at once", me(token) == 401)
    print(f"      a consent request holds: {consent}")
    used_again(run, way, challenge)
    login = way.challenges.get("login_challenge", "")
    status = httpx.get(
        f"{ADMIN}/admin/oauth2/auth/requests/login",
        params={"login_challenge": login},
        timeout=30,
    ).status_code
    print(f"      a sign-in used before answers {status}")


def used_again(run: Run, way: Way, challenge: str) -> None:
    """A consent used before, as Hydra answers it: asked for and accepted
    again. The code it then gives goes to the app alone, and only the
    app's PKCE verifier redeems it."""
    status = httpx.get(
        f"{ADMIN}/admin/oauth2/auth/requests/consent",
        params={"consent_challenge": challenge},
        timeout=30,
    ).status_code
    accepted = httpx.put(
        f"{ADMIN}/admin/oauth2/auth/requests/consent/accept",
        params={"consent_challenge": challenge},
        json={"grant_scope": [], "grant_access_token_audience": []},
        timeout=30,
    )
    second = ""
    if accepted.is_success:
        second = way.follow(str(accepted.json().get("redirect_to", "")))
    code = parse_qs(urlsplit(second).query).get("code", [""])[0]
    print(
        f"      a consent used before answers {status}, accepted again "
        f"{accepted.status_code}, a second code: {bool(code)}"
    )
    if not code:
        return
    without = httpx.post(
        f"{PUBLIC}/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": way.redirect,
            "client_id": way.app["client_id"],
            "code_verifier": secrets.token_urlsafe(48),
        },
        timeout=30,
    )
    run.check(
        "a second code is refused without the app's verifier",
        without.status_code == 400,
        f"{without.status_code}, error {without.json().get('error')}",
    )


def _audience(token: str) -> object:
    said = httpx.post(
        f"{ADMIN}/admin/oauth2/introspect", data={"token": token}, timeout=30
    ).json()
    return said.get("aud")


def _challenge(page: str) -> str:
    found = re.search(r'name="consent_challenge" value="([^"]+)"', page)
    return html.unescape(found.group(1)) if found else ""


def _consent_request(challenge: str) -> str:
    """The fields of a consent request at the admin API, and what it asks
    for. Never the challenge."""
    answer = httpx.get(
        f"{ADMIN}/admin/oauth2/auth/requests/consent",
        params={"consent_challenge": challenge},
        timeout=30,
    )
    body = answer.json()
    asked = {
        k: body.get(k) for k in ("requested_scope", "requested_access_token_audience")
    }
    return f"fields {sorted(body)}, asked {asked}"


def another_app(browser: httpx.Client) -> None:
    """A second app allowed, so the connections fill two pages of one."""
    app = register("Second app", BACK)
    way = Way(browser, app, BACK)
    at = way.start()
    if way.pages and "Allow" in way.pages[-1]:
        way.allow(at)


def refuses_a_host(run: Run, browser: httpx.Client) -> None:
    """The service sends no browser to a host not allowed: it refuses the
    app at the server and says so on a page of its own."""
    app = register("Elsewhere", NOT_ALLOWED)
    way = Way(browser, app, NOT_ALLOWED)
    at = way.start()
    page = way.pages[-1] if way.pages else ""
    run.check(
        "an app going back to a host not allowed is refused on a page",
        not at.startswith(NOT_ALLOWED) and "This app cannot connect" in page,
    )


def refuses_a_user(run: Run, mailbox: SyncMailboxClient) -> None:
    user = mailbox.create_user(f"live connect {secrets.token_hex(3)}", ui_sign_in=True)
    made = mailbox.set_password(user.id).password
    if made is None:
        sys.exit("connect: the service made no one-time password")
    one_time = made.get_secret_value()
    own = secrets.token_urlsafe(18)
    with httpx.Client(base_url=SERVICE, timeout=60, follow_redirects=True) as browser:
        asked = ui_sign_in(browser, user.name, one_time)
        browser.post(
            "/ui/password",
            data={
                "csrf_token": csrf_of(asked.text),
                "current_password": one_time,
                "new_password": own,
                "repeat_password": own,
            },
        )
        app = register("No factor", BACK)
        way = Way(browser, app, BACK)
        way.start()
        page = way.pages[-1] if way.pages else ""
        run.check(
            "a user without a second factor reads what is missing",
            "/ui/second-factor" in page,
        )
    mailbox.delete_user(user.id)


def server_answers(run: Run, user_id: str) -> None:
    """What the admin API answers where the service relies on it."""
    with httpx.Client(base_url=ADMIN, timeout=30) as hydra:
        for kind in ("login", "consent"):
            unknown = hydra.get(
                f"/admin/oauth2/auth/requests/{kind}",
                params={f"{kind}_challenge": secrets.token_urlsafe(24)},
            )
            run.check(
                f"an unknown {kind} challenge answers 4xx",
                400 <= unknown.status_code < 500,
                f"{unknown.status_code}, error {unknown.json().get('error')}",
            )
        paged = hydra.get(
            "/admin/oauth2/auth/sessions/consent",
            params={"subject": user_id, "page_size": "1"},
        )
        more = 'rel="next"' in paged.headers.get("link", "")
        run.check(
            "the connections answer a list",
            paged.status_code == 200 and isinstance(paged.json(), list),
            f"{len(paged.json())} on a page of 1, next page in Link: {more}",
        )
        ended = hydra.delete(
            "/admin/oauth2/auth/sessions/consent",
            params={"subject": user_id, "all": "true"},
        )
        run.check(
            "ending all connections answers 204",
            ended.status_code == 204,
            str(ended.status_code),
        )


def main() -> int:
    env = read_env()
    admin_db = administrator(env)
    run = Run()
    try:
        httpx.get(f"{ADMIN}/health/ready", timeout=5).raise_for_status()
    except httpx.HTTPError:
        sys.exit("connect: the test authorization server does not answer")
    folder = Path(tempfile.mkdtemp(prefix="mailbox-connect-"))
    with role(admin_db) as on:
        password = folder / f"{on.name}.password"
        password.write_text(on.password, encoding="utf-8")
        process = _service(folder, on.url, password)
        try:
            env_of = _env(folder, on.url, password)
            first = bootstrap(env_of, SERVICE)
            mailbox = SyncMailboxClient(SERVICE, first.token)
            with httpx.Client(
                base_url=SERVICE, timeout=60, follow_redirects=True
            ) as setup:
                ui_sign_in(setup, first.name, first.password)
                secret, step = add_authenticator(setup, first.password)
            run.check("an authenticator app is added", bool(secret))
            browser, ok = signed_in_with_code(first.name, first.password, secret, step)
            run.check("the person signs in with a code", ok)
            try:
                connects(run, browser, mailbox)
                another_app(browser)
                refuses_a_host(run, browser)
            finally:
                browser.close()
            refuses_a_user(run, mailbox)
            server_answers(run, mailbox.get_me().user_id)
        finally:
            process.terminate()
            process.wait(timeout=30)
    print(TITLE)
    return run.finish()


if __name__ == "__main__":
    raise SystemExit(main())
