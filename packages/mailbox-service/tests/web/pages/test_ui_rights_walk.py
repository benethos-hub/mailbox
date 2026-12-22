"""The service checks, the UI hides (UI.md 8 rule 3, PERMISSIONS.md 1
rule 4): every route of the UI, opened by a signed-in user without any
right, is refused, but for the pages every signed-in user may open."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import Folder, Grant, Message, ProviderType
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.domain.webhooks.service import WebhookCreate
from benethos_mailbox_service.errors import NotFoundError
from benethos_mailbox_service.web.pages import templates
from benethos_mailbox_service.web.pages.deps import Actor, Viewer
from benethos_mailbox_service.web.pages.session import Left

from ...conftest import (
    ADMIN,
    CHEAP,
    browser_admin,
    browser_user,
    create_account,
    memory_of,
)
from ...ui_helpers import csrf_of, sign_in
from .route_helpers import iter_route_contexts

pytestmark = pytest.mark.usefixtures("master_key")

# Pages every signed-in user may open. The lists show only what the
# caller may see, the steps of a sign-in at a provider hold only what
# the user started, the two pages an authorization server sends an app's
# sign-in and consent to only lead on, the rest is the user's own or the
# API's documentation.
EVERY_USER_SEES = {
    "/ui",
    "/ui/accounts",
    "/ui/mail",
    "/ui/sends",
    "/ui/password",
    "/ui/second-factor",
    "/ui/docs",
    "/ui/docs/static/{path:path}",
    "/ui/openapi.json",
    "/ui/oauth/{provider}/callback",
    "/ui/oauth/{provider}/finish",
    "/ui/oauth/{provider}/device/{sign_in_id}",
    "/ui/connect/login",
    "/ui/connect/consent",
    # The two they lead to: what an app asks this user for.
    "/ui/connect/sign-in",
    "/ui/connect/allow",
}
# What every signed-in user may change: its own password, second factor
# and time zone, and the sign-in at a provider or of an app the user
# started, which is refused for not being there.
EVERY_USER_CHANGES = {
    "/ui/oauth/{provider}/device/{sign_in_id}",
    "/ui/connect/allow",
    "/ui/password",
    "/ui/time-zone",
    "/ui/second-factor/codes",
    *(
        f"/ui/second-factor/{way}/{step}"
        for way in ("totp", "passkeys")
        for step in ("begin", "cancel", "confirm", "remove", "rename")
    ),
}
# Not walked: the sign-in and sign-out, and the files of every page.
NOT_WALKED = {"/ui/login", "/ui/login/code", "/ui/logout", "/ui/static"}
# A form whose empty fields the route refuses before it asks for the
# right. Filled, the refusal can come only from the right. A value in
# braces is the id of a record of the walk.
HOOK = {"url": "https://hooks.example.org/mail", "events": "message.created"}
FILLED: dict[str, dict[str, str | list[str]]] = {
    "/ui/accounts": {
        "email": "added@example.org",
        "display_name": "Added",
        "provider": "memory",
    },
    "/ui/accounts/{account_id}/mail/{message_id}/keywords": {"add": "project-x"},
    "/ui/accounts/{account_id}/mail/{message_id}/move": {"folder": "archive"},
    "/ui/accounts/{account_id}/mail/batch": {"ids": ["m1"], "action": "read"},
    "/ui/accounts/{account_id}/folders": {"name": "Projects"},
    "/ui/accounts/{account_id}/folders/change": {
        "folder": "archive",
        "name": "Papers",
        "was_name": "Archive",
    },
    "/ui/users/batch": {"user": ["{user_id}"], "action": "disable"},
    # Asks for the right first, filled so that nothing else could refuse it.
    "/ui/users/{user_id}/about": {"name": "renamed", "description": "By the walk"},
    "/ui/users/{user_id}/tokens/revoke": {"token": ["{token_id}"]},
    "/ui/users/{user_id}/connections/{app_id}/end": {},
    "/ui/webhooks": {**HOOK, "every": "1"},
    "/ui/webhooks/{webhook_id}": {**HOOK, "every": "1"},
}
REFUSED = {400, 403, 404}
# The two refusals that say a right is missing: by its name, and for an
# account none of the user's rights reaches, as if there were none.
NO_RIGHT = ("needs the right to", "This account does not exist, or no longer.")
NOTICE = re.compile(r'class="notice err[^"]*"[^>]*>(.*?)</div>', re.S)


MCP = "https://mcp.example.org/mcp"


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The errors the forms hand to the page that follows, which the user
    may not be allowed to open."""
    found: list[str] = []
    leave_next = templates.leave_next

    def kept(request: Request, left: Left) -> None:
        if left.error:
            found.append(left.error)
        leave_next(request, left)

    monkeypatch.setattr(templates, "leave_next", kept)
    return found


@pytest.fixture
def server() -> MemoryAuthorizationServer:
    """An authorization server with one app, so that the routes of
    connected apps reach their check."""
    found = MemoryAuthorizationServer()
    found.register("Claude", ("https://claude.example/back",), "app1")
    return found


@pytest.fixture
def walked(
    messages: list[Message], server: MemoryAuthorizationServer
) -> tuple[Settings, Services, str]:
    """The service without a limit of requests or of failed proofs, since
    the walk sends many, an account of the memory adapter and connected
    apps."""
    settings = Settings(
        storage="memory",
        rate_limit_per_minute=0,
        rate_limit_anonymous_per_minute=0,
        sign_in_failures=10_000,
        connect_resources=[MCP],
        connect_second_factor=False,
    )

    def factory(kind: ProviderType, *_: Any) -> MemoryProvider:
        return MemoryProvider(messages=messages)

    services = build_services(
        settings,
        provider_factory=factory,
        password_hasher=CHEAP,
        authorization=server,
    )
    services.vault.initialize()
    account = create_account(services.accounts, ProviderType.MEMORY, "me@example.com")
    return settings, services, account.id


def _routes(routes: Sequence[Any]) -> list[tuple[str, str]]:
    found = []
    for context in iter_route_contexts(routes):
        path = context.path
        if not (path == "/ui" or path.startswith("/ui/")) or path in NOT_WALKED:
            continue
        for method in sorted(getattr(context, "methods", None) or set()):
            if method != "HEAD":
                found.append((method, path))
    return found


def _url(path: str, ids: dict[str, str]) -> str:
    return re.sub(r"\{(\w+)(?::path)?\}", lambda m: ids[m.group(1)], path)


def _filled(
    fields: dict[str, str | list[str]], ids: dict[str, str]
) -> dict[str, str | list[str]]:
    """``fields`` with the ids of the walk in place of their names."""
    return {
        key: [_url(one, ids) for one in value]
        if isinstance(value, list)
        else _url(value, ids)
        for key, value in fields.items()
    }


def not_refused(
    app: FastAPI, client: TestClient, ids: dict[str, str], said: list[str]
) -> list[str]:
    """The routes the signed-in ``client`` was not refused for a missing
    right: a page it opened, a form that went through, and one refused
    for another reason, such as a field left out, which would hide that
    nobody asks for the right."""
    token = csrf_of(client.get("/ui").text)
    found = []
    # The pages first: what a refused form says stands on the page opened
    # after it, and would pass for a refusal of that page.
    for method, path in sorted(_routes(app.routes), key=lambda r: r[0] != "GET"):
        url = _url(path, ids)
        if method == "GET":
            if path in EVERY_USER_SEES:
                continue
            answer = client.get(url, follow_redirects=False)
            # A record that is not there answers like one nobody may see:
            # only the words tell that the right was asked for.
            if answer.status_code not in REFUSED or not any(
                text in answer.text for text in NO_RIGHT
            ):
                found.append(f"GET {path} {answer.status_code}")
            continue
        if path in EVERY_USER_CHANGES:
            continue
        fields = _filled(FILLED.get(path, {}), ids)
        said.clear()
        answer = client.post(
            url, data={"csrf_token": token, **fields}, follow_redirects=False
        )
        why = " ".join(said) if answer.status_code == 303 else answer.text
        expected = answer.status_code == 303 or answer.status_code in REFUSED
        if not expected or not any(text in why for text in NO_RIGHT):
            found.append(f"{method} {path} {answer.status_code}")
    return found


def _records(
    services: Services, account_id: str, server: MemoryAuthorizationServer
) -> tuple[dict[str, str], Callable[[], tuple[Any, ...]]]:
    """Records of the administrator to fill the paths with, and what
    they hold, to see that the walk changed none of them."""
    role = services.roles.create_role(
        ADMIN, "reader", [Grant(accounts=["*"], allow=["mail.read"])]
    )
    other = services.users.create_user(ADMIN, "other", [], [])
    token = services.auth.issue_token(other.id, "laptop").token
    consent = server.start_consent("app1", other.id)
    asyncio.run(server.accept_consent(consent, ("mail",), (MCP,)))
    hook = services.webhooks.create_webhook(
        ADMIN, WebhookCreate(url="https://hooks.example.com/mail")
    )
    ids = {
        "account_id": account_id,
        "message_id": "m1",
        "thread_id": "m1",
        "draft_id": "d1",
        "attachment_id": "a1",
        "job_id": "j1",
        "role_id": role.id,
        "user_id": other.id,
        "token_id": token.id,
        "webhook_id": hook.id,
        "provider": "microsoft",
        "sign_in_id": "s1",
        "step": "microsoft",
        "name": "log_level",
        "app_id": "app1",
        "passkey_id": "p1",
        "device_id": "d1",
        "path": "swagger-ui.css",
    }
    memory = memory_of(services, account_id)
    memory.folders.append(Folder(id="archive", name="Archive"))

    repositories = services.repositories

    def held() -> tuple[Any, ...]:
        """Every record a form of the walk could make, change or remove.
        The user who walks is left out: signing in touches it."""
        return (
            repositories.accounts.list(),
            [user for user in repositories.users.list() if user.name != "nobody"],
            repositories.roles.list(),
            repositories.tokens.list_for_user(other.id),
            repositories.webhooks.list(),
            [message.model_dump() for message in memory.messages],
            [folder.model_dump() for folder in memory.folders],
            repositories.settings.state(),
            [c.app.id for c in asyncio.run(server.connections(other.id))],
            services.settings.live.newest(),
            # What the audit keeps beside the sign-ins: a refused form writes
            # none.
            [
                record.activity
                for record in repositories.audit.list(limit=500, before=None)
                if not record.activity.startswith("auth.")
            ],
        )

    return ids, held


def test_every_route_refuses_a_user_without_any_right(
    walked: tuple[Settings, Services, str],
    server: MemoryAuthorizationServer,
    said: list[str],
) -> None:
    settings, services, account_id = walked
    ids, held = _records(services, account_id, server)
    app = create_app(settings, services)
    client = TestClient(app)
    sign_in(client, *browser_user(services, name="nobody"))
    before = held()
    assert not_refused(app, client, ids, said) == []
    assert held() == before


def test_the_filled_forms_go_through_with_the_right(
    walked: tuple[Settings, Services, str], server: MemoryAuthorizationServer
) -> None:
    """The counter-check of the filled forms: with every right each is
    done, so for a user without one only the right can refuse it."""
    settings, services, account_id = walked
    ids, _ = _records(services, account_id, server)
    client = TestClient(create_app(settings, services))
    sign_in(client, *browser_admin(services))
    token = csrf_of(client.get("/ui").text)
    refused = []
    for path, fields in FILLED.items():
        data = {"csrf_token": token, **_filled(fields, ids)}
        answer = client.post(_url(path, ids), data=data, follow_redirects=False)
        location = answer.headers.get("location", "/ui")
        if path == "/ui/webhooks":
            # The webhook of the walk is the administrator's of the
            # services, which this user does not see: it changes its own.
            ids = {**ids, "webhook_id": location.rpartition("/")[2]}
        back = client.get(location).text
        if answer.status_code != 303 or NOTICE.search(back):
            refused.append(f"{path} {answer.status_code}")
    assert refused == []


def test_the_own_page_is_open_to_a_user_without_any_right(
    walked: tuple[Settings, Services, str],
) -> None:
    settings, services, _ = walked
    client = TestClient(create_app(settings, services))
    sign_in(client, *browser_user(services, name="nobody"))
    [me] = services.users.list_users(ADMIN, name="nobody")
    assert client.get(f"/ui/users/{me.id}").status_code == 200


def test_a_route_without_a_check_is_found(
    walked: tuple[Settings, Services, str],
    server: MemoryAuthorizationServer,
    said: list[str],
) -> None:
    settings, services, account_id = walked
    ids, _ = _records(services, account_id, server)
    app = create_app(settings, services)

    @app.get("/ui/unguarded")
    async def unguarded(caller: Viewer) -> PlainTextResponse:
        return PlainTextResponse("shown")

    @app.get("/ui/unguarded/{draft_id}")
    async def not_there(draft_id: str, caller: Viewer) -> PlainTextResponse:
        raise NotFoundError(f"no draft {draft_id}")

    @app.post("/ui/unguarded")
    async def change_unguarded(caller: Actor) -> RedirectResponse:
        return RedirectResponse("/ui", status_code=303)

    @app.post("/ui/unguarded/field")
    async def refused_for_a_field(request: Request, caller: Actor) -> Response:
        return templates.back(request, "/ui", error="A name is missing.")

    client = TestClient(app)
    sign_in(client, *browser_user(services, name="nobody"))
    assert not_refused(app, client, ids, said) == [
        "GET /ui/unguarded 200",
        "GET /ui/unguarded/{draft_id} 404",
        "POST /ui/unguarded 303",
        "POST /ui/unguarded/field 303",
    ]
