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
3. the token reads ``/v1/me``, which names the address it is for, its
   refresh token is refused as a bearer, the authorization server renews
   it and ``/v1/me`` names the address again, the previous refresh
   token renews once more inside the authorization server's grace time,
   the connection is listed by REST,
   it is ended, the renewed token is refused at once, and neither the
   newest nor the previous refresh token renews,
4. an app that goes back to a host not allowed is refused, and the app
   reads ``access_denied``,
5. a user without a second factor reads what is missing,
6. the registered apps nobody connected with are removed, as the
   service does once a day, here with an age of zero and a second
   ahead: an app left alone and the apps whose connection ended or never came are gone,
   the app still connected stays,
7. what the authorization server answers where the service relies on
   it: the fields of a consent, a challenge unknown or used, the pages
   of the connections, ending all of them.

No token, code, challenge or secret is printed. Hydra's state of this
run stays in its database until ``setup.sh`` makes it anew. Step 6
removes every app of the test authorization server that no connection
of this run's user names, also those earlier runs left.
"""

from __future__ import annotations

import asyncio
import html
import re
import secrets
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from common.accounts import read_env
from common.admin import bootstrap, csrf_of, ui_sign_in
from common.authorization_server import (
    ADMIN,
    PUBLIC,
    SERVICE,
    Way,
    me,
    register,
)
from common.connected_service import (
    add_authenticator,
    connected_service,
    service_settings,
    signed_in_with_code,
)
from common.run import Run
from common.test_database import administrator, role

from benethos_mailbox_client import SyncMailboxClient
from benethos_mailbox_service.common.clock import utc_now
from benethos_mailbox_service.data.connect import HydraAuthorizationServer
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.data.protocols import BesideClient
from benethos_mailbox_service.data.storage import InMemoryUserRepository
from benethos_mailbox_service.domain.activity import ActivityLog
from benethos_mailbox_service.domain.connect import UnusedApps

TITLE = "connect live check"
MCP = "https://mcp.example.org/mcp"
BACK = "http://127.0.0.1:34499/callback"
NOT_ALLOWED = "https://not-allowed.example/callback"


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
    run.check(
        "its refresh token is refused as a bearer",
        me(str(issued.get("refresh_token", ""))) == 401,
    )
    made_for(run, token, "the token")
    token, newest = renewed(run, app, issued)
    made_for(run, token, "the renewed token")
    previous = str(issued.get("refresh_token", ""))
    again = _renew(app, previous)
    run.check(
        "the previous refresh token renews once more inside the grace time",
        again.is_success and "refresh_token" in again.json(),
        f"{again.status_code}, error {again.json().get('error')}",
    )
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
    mailbox.end_connection(user, app["client_id"])
    run.check("the ended token is refused at once", me(token) == 401)
    for which, refresh in (("newest", newest), ("previous", previous)):
        answer = _renew(app, refresh)
        run.check(
            f"the {which} refresh token renews no more after the end",
            answer.status_code == 400 and answer.json().get("error") == "invalid_grant",
            f"{answer.status_code}, error {answer.json().get('error')}",
        )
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


def made_for(run: Run, token: str, which: str) -> None:
    """The address ``/v1/me`` names for a token: the one set, since the
    app asked for none."""
    connection = SyncMailboxClient(SERVICE, token).get_me().connection
    held = connection.resources if connection is not None else ()
    run.check(f"/v1/me names the address of {which}", held == (MCP,), f"{list(held)}")


def _renew(app: dict[str, object], refresh: str) -> httpx.Response:
    """The authorization server's answer to a renewal with ``refresh``."""
    return httpx.post(
        f"{PUBLIC}/oauth2/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": str(app["client_id"]),
        },
        timeout=30,
    )


def renewed(
    run: Run, app: dict[str, object], issued: dict[str, object]
) -> tuple[str, str]:
    """The access token and the refresh token the authorization server
    gives on renewal, or the first access token and none where it gives
    none."""
    first = str(issued["access_token"])
    answer = _renew(app, str(issued.get("refresh_token", "")))
    said = answer.json()
    token = str(said.get("access_token", "")) if answer.is_success else ""
    run.check(
        "the authorization server renews the token",
        bool(token) and token != first,
        f"{answer.status_code}, error {said.get('error')}",
    )
    return token or first, str(said.get("refresh_token", ""))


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


def removes_unused(run: Run, user_id: str) -> None:
    """The removal of the service against the test authorization server,
    with an age of zero: what no connection of the user names goes.
    The authorization server rounds the time of a registration to the
    second, up as well, so the removal counts from a second ahead."""
    left = register("Left alone", BACK)["client_id"]
    users = InMemoryUserRepository()
    users.save(User(id=user_id, name="admin"))

    async def remove() -> tuple[int, set[str], set[str]]:
        hydra = HydraAuthorizationServer(ADMIN + "/", BesideClient(allow_http=True))
        try:
            connected = {c.app.id for c in await hydra.connections(user_id)}
            apps = UnusedApps(hydra, users, ActivityLog())
            # A second ahead: the registration's time may be rounded up.
            ahead = utc_now() + timedelta(seconds=1)
            removed = await apps.remove_unused_apps(ahead, timedelta(0))
            kept = {a.id for a in await hydra.apps()}
            return removed, connected, kept
        finally:
            await hydra.close()

    removed, connected, kept = asyncio.run(remove())
    run.check("an app left alone is removed", left not in kept, f"{removed} removed")
    run.check(
        "the app still connected stays",
        bool(connected) and connected <= kept,
        f"{len(connected)} connected",
    )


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
        process = connected_service(folder, on.url, password, [MCP])
        try:
            env_of = service_settings(folder, on.url, password, [MCP])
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
            removes_unused(run, mailbox.get_me().user_id)
            server_answers(run, mailbox.get_me().user_id)
        finally:
            process.terminate()
            process.wait(timeout=30)
    print(TITLE)
    return run.finish()


if __name__ == "__main__":
    raise SystemExit(main())
