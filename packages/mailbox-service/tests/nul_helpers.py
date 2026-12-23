"""A NUL sent to everything a request can carry, for the tests on each
storage: every part of a path, every filter, every text of a body and
every field of a form. PostgreSQL takes no NUL in a text, SQLite does.

What there is to send comes from the application itself: the operations
from the OpenAPI document, the pages from the routes, and the names of a
page's filters and fields from what its route asks the request for. So a
new route is walked without a line here."""

from __future__ import annotations

import asyncio
import re
from contextlib import suppress
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.datastructures import FormData, ImmutableMultiDict, QueryParams

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import (
    Folder,
    FolderRole,
    Grant,
    Message,
    ProviderType,
)
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.domain.discovery import DiscoveryService
from benethos_mailbox_service.domain.webhooks.service import WebhookCreate
from benethos_mailbox_service.errors import NotFoundError, StorageError
from benethos_mailbox_service.web.pages.session import COOKIE, CSRF_FIELD
from benethos_mailbox_service.web.state import app_sessions

from .body_helpers import Schemas, names, put, texts, texts_said
from .conftest import (
    ADMIN,
    CHEAP,
    UI_PASSWORD,
    admin_bearer,
    browser_admin,
    create_account,
    memory_of,
)
from .oauth_fake import TokenEndpoint, code, oauth_client
from .request_helpers import BODIES, FILLED, QUERIES
from .route_helpers import iter_route_contexts
from .ui_helpers import csrf_of, sign_in, try_sign_in

NUL = "a\x00b"
IN_A_PATH = "a%00b"
MCP = "https://mcp.example.org/mcp"
_PART = re.compile(r"\{(\w+)(?::path)?\}")
# The password a form asks for once more before its step.
_PROOFS = {"password", "current_password"}


class _Provider(TokenEndpoint):
    """A provider that takes every sign-in with a code, so that its start
    looks up what the request names."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.replies = [code()]
        return super().__call__(request)


async def _no_server(*_: object) -> frozenset[str]:
    return frozenset()


async def _no_refusal(*_: object) -> None:
    return None


class Indexed(MemoryProvider):
    """An account whose messages the service gives ids of its own, looked
    up in its index, as over IMAP."""

    stable_ids = False


class World:
    """A service on the storage ``chosen`` names, with an administrator
    of the API and one of the UI."""

    def __init__(self, messages: list[Message], **chosen: Any) -> None:
        settings = Settings(
            sync_interval=0,
            rate_limit_per_minute=0,
            rate_limit_anonymous_per_minute=0,
            sign_in_failures=1_000_000,
            connect_resources=[MCP],
            connect_second_factor=False,
            **chosen,
        )
        self.server = MemoryAuthorizationServer()
        self.server.register("Claude", ("https://claude.example/back",), "app1")
        self.services: Services = build_services(
            settings,
            provider_factory=lambda *_, **__: Indexed(messages=messages),
            password_hasher=CHEAP,
            authorization=self.server,
            oauth_clients={ProviderType.MICROSOFT: oauth_client(_Provider())},
            discovery=DiscoveryService([], _no_server, _no_refusal),
        )
        self.services.vault.initialize()
        self.app: FastAPI = create_app(settings, self.services)
        self.bearer = admin_bearer(self.services)
        self.browser = browser_admin(self.services)
        self._made = 0
        self.last: dict[str, str] = {}
        self.ids()

    def ids(self) -> dict[str, str]:
        """New records, one for each id a path names. Those before them go,
        so that the lists of the pages stay short."""
        self._made += 1
        held = self.services.repositories
        for name, records in (
            ("account_id", held.accounts),
            ("user_id", held.users),
            ("role_id", held.roles),
            ("webhook_id", held.webhooks),
        ):
            # A route of the walk may have deleted it already.
            with suppress(NotFoundError):
                records.delete(self.last.get(name, ""))
        account = create_account(
            self.services.accounts, ProviderType.MEMORY, f"me{self._made}@example.com"
        )
        memory_of(self.services, account.id).folders += [
            Folder(id="archive", name="Archive"),
            Folder(id="trash", name="Trash", role=FolderRole.TRASH),
        ]
        listed = asyncio.run(
            self.services.mailbox.list_messages(
                ADMIN, account.id, folder_id=None, limit=1, cursor=None
            )
        )
        message = listed.items[0].id
        grant = Grant(accounts=["*"], allow=["mail.read"])
        role = self.services.roles.create_role(ADMIN, f"r{self._made}", [grant])
        user = self.services.users.create_user(
            ADMIN, f"user {self._made}", [], [grant], ui_sign_in=True
        )
        consent = self.server.start_consent("app1", user.id)
        asyncio.run(self.server.accept_consent(consent, ("mail",), (MCP,)))
        hook = self.services.webhooks.create_webhook(
            ADMIN, WebhookCreate(url="https://hooks.example.org/mail")
        )
        self.last = {
            "account_id": account.id,
            "message_id": message,
            "thread_id": message,
            "folder_id": "archive",
            "draft_id": "d1",
            "attachment_id": "a1",
            "job_id": "j1",
            "role_id": role.id,
            "user_id": user.id,
            "token_id": self.services.auth.issue_token(user.id, "laptop").token.id,
            "webhook_id": hook.id,
            "provider": "microsoft",
            "sign_in_id": "s1",
            "app_id": "app1",
            "passkey_id": "p1",
            "device_id": "d1",
            "secret": "none",
            "step": "microsoft",
            "name": "log_level",
            "path": "swagger-ui.css",
        }
        return self.last


@dataclass
class Walked:
    """``sent``: each input a NUL was sent to, as ``<method> <route>
    <where>``. ``failed``: those that answered a failure of the service,
    with the status, and those whose storage failed, whatever a page made
    of it. ``let_through``: the routes that did not refuse one in their
    path or query."""

    sent: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    let_through: set[str] = field(default_factory=set)
    _broken: list[str] = field(default_factory=list)

    def watch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Note every failure of the storage from now on: a form answers
        one with a page, and the audit with a line of the log."""
        real = StorageError.__init__

        def noted(error: StorageError, *said: Any, **more: Any) -> None:
            self._broken.append(type(error).__name__)
            real(error, *said, **more)

        monkeypatch.setattr(StorageError, "__init__", noted)

    def saw(self, route: str, where: str, status: int) -> None:
        self.sent.append(f"{route} {where}")
        # 501 is the account's: its provider cannot do this, whatever was
        # sent.
        if (status >= 500 and status != 501) or self._broken:
            what = ", ".join([str(status), *self._broken])
            self.failed.append(f"{route} {where}: {what}")
        self._broken.clear()
        if status != 400 and where.startswith(("path", "query")):
            self.let_through.add(route)


# --- the API ------------------------------------------------------------------


def walk_the_api(
    world: World, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> Walked:
    """A NUL in each input of every operation, one at a time, as the
    administrator."""
    document = world.app.openapi()
    walked = Walked()
    walked.watch(monkeypatch)
    for path, item in sorted(document["paths"].items()):
        for method, operation in item.items():
            _walk_operation(world, client, walked, (method, path), operation)
    return walked


def _walk_operation(
    world: World,
    client: TestClient,
    walked: Walked,
    route: tuple[str, str],
    operation: dict[str, Any],
) -> None:
    method, path = route
    ids = world.ids()
    schema = (
        operation.get("requestBody", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema")
    )
    whole = Schemas(world.app.openapi()).smallest(schema) if schema else None
    body = BODIES.get(operation["operationId"], whole)
    filters = QUERIES.get(operation["operationId"], {})

    def ask(where: str, url: str, **sent: Any) -> None:
        said = {"params": filters, "json": body, **sent}
        answer = client.request(method, url, headers=world.bearer, **said)
        walked.saw(f"{method.upper()} {path}", where, answer.status_code)

    for part in _PART.findall(path):
        ask(f"path {part}", url_of(path, {**ids, part: IN_A_PATH}))
    for each in operation.get("parameters", []):
        if each["in"] == "query":
            sent = {**filters, each["name"]: NUL}
            ask(f"query {each['name']}", url_of(path, ids), params=sent)
    for place in texts(whole):
        where = ".".join(str(step) for step in place)
        ask(f"body {where}", url_of(path, ids), json=put(NUL, body, whole, place))
    # Past the checks of a shape too, such as that of a URL.
    for place, said in texts_said(body):
        where = ".".join(str(step) for step in place)
        shaped = put(f"{said}{NUL}", body, whole, place)
        ask(f"body {where}, in its shape", url_of(path, ids), json=shaped)
    for *place, _ in names(whole):
        where = ".".join(str(step) for step in place)
        sent = put({NUL: "x"}, body, whole, tuple(place))
        ask(f"body {where}, a name in it", url_of(path, ids), json=sent)


def url_of(path: str, ids: dict[str, str]) -> str:
    return _PART.sub(lambda m: ids[m[1]], path)


# --- the pages ----------------------------------------------------------------


class _Asked:
    """The names of the filters and fields the routes ask a request for."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.query: set[str] = set()
        self.form: set[str] = set()
        for way in ("__getitem__", "__contains__", "getlist"):
            self._watch(monkeypatch, way, getattr(ImmutableMultiDict, way))

    def _watch(self, monkeypatch: pytest.MonkeyPatch, way: str, real: Any) -> None:
        def noted(held: ImmutableMultiDict[str, Any], name: Any) -> Any:
            if isinstance(held, QueryParams):
                self.query.add(name)
            elif isinstance(held, FormData):
                self.form.add(name)
            return real(held, name)

        monkeypatch.setattr(ImmutableMultiDict, way, noted)


Fields = dict[str, list[str]]


class _Forms(HTMLParser):
    """The forms of a page. ``posts``: those that post, by their address,
    each with its fields as a browser would send them. ``filters``: the
    names of the fields of the others, which end up in a query."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.posts: dict[str, Fields] = {}
        self._gets: Fields = {}
        self._fields: Fields | None = None
        self._select: str | None = None
        self.feed(page)

    @property
    def filters(self) -> set[str]:
        return set(self._gets)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        said = dict(attrs)
        name, value = said.get("name") or "", said.get("value") or ""
        if tag == "form":
            posts = (said.get("method") or "").lower() == "post"
            action = said.get("action") or ""
            self._fields = self.posts.setdefault(action, {}) if posts else self._gets
        if self._fields is None:
            return
        if tag == "select":
            self._select = name
        elif tag == "option" and self._select:
            if "selected" in said or self._select not in self._fields:
                self._fields[self._select] = [value]
        elif tag in ("input", "textarea") and name:
            sent = self._fields.setdefault(name, [])
            if said.get("type") not in ("checkbox", "radio") or "checked" in said:
                sent.append(value)

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._fields = None
        elif tag == "select":
            self._select = None


class _Pages:
    """The administrator's browser, signed in again after a form that
    ended its session."""

    def __init__(self, world: World, client: TestClient) -> None:
        self._world = world
        self._client = client
        self._token = ""

    def ask(self, method: str, url: str, **sent: Any) -> httpx.Response:
        sessions = app_sessions(self._world.app)
        if not sessions.known(self._client.cookies.get(COOKIE)):
            sign_in(self._client, *self._world.browser)
            self._token = csrf_of(self._client.get("/ui").text)
        if method == "GET":
            sent.pop("data", None)
        else:
            sent["data"] = {**sent.get("data", {}), CSRF_FIELD: self._token}
        return self._client.request(method, url, follow_redirects=False, **sent)


def _fields_of(path: str, forms: dict[str, Fields], ids: dict[str, str]) -> Fields:
    """What a form of the route sends: as a page holds it, the fields of
    ``FILLED`` filled, and the password where it asks for it."""
    pattern = re.compile(_PART.sub("[^/]+", path))
    fields: Fields = {}
    for action, held in forms.items():
        if pattern.fullmatch(action.partition("?")[0]):
            fields = {name: list(values) for name, values in held.items()}
    for name, value in FILLED.get(path, {}).items():
        values = value if isinstance(value, list) else [value]
        fields[name] = [url_of(each, ids) for each in values]
    for name in _PROOFS & fields.keys():
        fields[name] = [UI_PASSWORD]
    return fields


def _routes(app: FastAPI) -> list[tuple[str, str]]:
    """The routes of the UI, those that show a page first: the forms the
    others take stand on them."""
    found = [
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        if context.path == "/ui" or context.path.startswith("/ui/")
        for method in (getattr(context, "methods", None) or set()) - {"HEAD"}
    ]
    return sorted(found, key=lambda route: (route[0] != "GET", route[1]))


def walk_the_pages(
    world: World, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> Walked:
    """A NUL in each part of a path, each filter and each field of every
    route of the UI, one at a time, as the administrator."""
    walked = Walked()
    walked.watch(monkeypatch)
    pages = _Pages(world, client)
    asked = _Asked(monkeypatch)
    forms: dict[str, Fields] = {}
    for method, path in _routes(world.app):
        _walk_route(world, pages, walked, asked, forms, (method, path))
    signing_in = try_sign_in(TestClient(world.app), NUL, NUL, NUL)
    walked.saw("POST /ui/login", "field name, unsigned", signing_in.status_code)
    return walked


def _walk_route(
    world: World,
    pages: _Pages,
    walked: Walked,
    asked: _Asked,
    forms: dict[str, Fields],
    route: tuple[str, str],
) -> None:
    """``forms``: the forms of the pages shown so far, to which the page
    of this route adds its own."""
    method, path = route
    changes = method != "GET"
    ids = world.ids() if changes else world.last
    fields = _fields_of(path, forms, ids) if changes else {}
    asked.query.clear()
    asked.form.clear()
    plain = pages.ask(method, url_of(path, ids), data=fields)
    if changes:
        # What the form changed or deleted, anew.
        ids = world.ids()
    elif "text/html" in plain.headers.get("content-type", ""):
        page = _Forms(plain.text)
        forms.update(page.posts)
        asked.query |= page.filters

    def ask(where: str, url: str, **sent: Any) -> None:
        answer = pages.ask(method, url, **sent)
        walked.saw(f"{method} {path}", where, answer.status_code)

    for part in _PART.findall(path):
        ask(f"path {part}", url_of(path, {**ids, part: IN_A_PATH}))
    for name in sorted(asked.query):
        ask(f"query {name}", url_of(path, ids), params={name: NUL})
    done = {CSRF_FIELD}
    # A field sent can lead the route to ask for another.
    while changes and (left := (asked.form | fields.keys()) - done):
        for name in sorted(left):
            data = {**_fields_of(path, forms, ids), name: [NUL]}
            ask(f"field {name}", url_of(path, ids), data=data)
            if any(said := fields.get(name, [])):
                data = {**data, name: [f"{said[0]}{NUL}"]}
                ask(f"field {name}, in its shape", url_of(path, ids), data=data)
        done |= left


# --- what happens beside a request --------------------------------------------


async def the_round_of_the_webhooks_goes_on(world: World) -> None:
    """0.19.0 stored a webhook for an account with a NUL. Its events are
    asked for in the round that posts those of every webhook."""
    hook = world.services.webhooks.create_webhook(
        ADMIN, WebhookCreate(url="https://hooks.example.org/mail")
    )
    world.services.repositories.webhooks.change(
        hook.id, url=hook.url, events=hook.events, accounts=[NUL]
    )
    await world.services.deliveries.deliver_due()


def refused_connect_is_audited(world: World, caplog: pytest.LogCaptureFixture) -> None:
    """An attempt to connect an account whose address holds a NUL is in
    the audit, with the NUL as the line of the log writes it."""
    client = TestClient(world.app, headers=world.bearer)
    body = {"provider": "memory", "email": f"{NUL}@example.org"}
    assert client.post("/v1/accounts", json=body).status_code == 400
    page = client.get("/v1/audit", params={"activity": "accounts.connect_failed"})
    [record] = page.json()["items"]
    assert record["detail"] == (
        r"could not connect a\x00b@example.org (memory): not a valid email address"
    )
    lines = [r for r in caplog.records if r.name.endswith("not_audited")]
    assert lines == []
