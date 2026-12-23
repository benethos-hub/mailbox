"""What a page asks of the caller's rights, and that every request of the
UI that changes something brings the session's token."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute

from benethos_mailbox_service.assembly import build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.web.pages.deps import (
    Viewer,
    changing,
    if_allowed,
    signed_in,
)
from benethos_mailbox_service.web.pages.navigation import mail_url
from benethos_mailbox_service.web.pages.session import PATH

from ...conftest import CHEAP
from ...route_helpers import iter_route_contexts

CHANGING = {"POST", "PUT", "PATCH", "DELETE"}
# Before a session exists, each step compares a hidden nonce with the one
# the browser holds in a cookie of the sign-in (routes/login.py).
BEFORE_A_SESSION = {f"{PATH}/login", f"{PATH}/login/code"}


def _calls(dependant: Dependant) -> Iterator[Any]:
    yield dependant.call
    for sub in dependant.dependencies:
        yield from _calls(sub)


def unchecked(routes: Sequence[BaseRoute]) -> list[str]:
    """The routes below the UI that change something without ``changing``
    among their dependencies, walked as the app holds them, so a route of
    a router of its own counts as well. A route FastAPI did not make has
    no dependencies to look at, and counts as without."""
    found = []
    for context in iter_route_contexts(routes):
        route = getattr(context, "original_route", context)
        methods = getattr(context, "methods", None) or set()
        path = context.path
        if not methods & CHANGING or not (path == PATH or path.startswith(f"{PATH}/")):
            continue
        if not isinstance(route, APIRoute) or changing not in set(
            _calls(route.dependant)
        ):
            found.append(f"{','.join(sorted(methods))} {path}")
    return found


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    """With an authorization server: without one the routes of connected
    apps are not there."""
    built = build_services(
        settings,
        password_hasher=CHEAP,
        oauth_clients={},
        authorization=MemoryAuthorizationServer(),
    )
    yield create_app(settings, built)
    built.close()


def test_every_request_of_the_ui_that_changes_something_brings_the_token(
    app: FastAPI,
) -> None:
    sign_in = {f"POST {path}" for path in BEFORE_A_SESSION}
    assert set(unchecked(app.routes)) == sign_in


# The pages someone without a session opens: signing in, the way back
# from a provider, whose answer the browser brings without its cookie, and
# the two an authorization server sends a browser to, for the same reason:
# each leads on, to a page that asks for the session.
WITHOUT_A_SESSION = {
    f"{PATH}/login",
    f"{PATH}/login/code",
    f"{PATH}/oauth/{{provider}}/callback",
    f"{PATH}/connect/login",
    f"{PATH}/connect/consent",
    f"{PATH}/static",
}


def open_pages(routes: Sequence[BaseRoute]) -> set[str]:
    """The routes below the UI that are read without a session: neither
    ``signed_in`` nor ``changing`` among their dependencies."""
    found = set()
    for context in iter_route_contexts(routes):
        route = getattr(context, "original_route", context)
        path = context.path
        if not (path == PATH or path.startswith(f"{PATH}/")):
            continue
        calls = set(_calls(route.dependant)) if isinstance(route, APIRoute) else set()
        if not calls & {signed_in, changing}:
            found.add(path)
    return found


def test_every_other_page_asks_for_a_session(app: FastAPI) -> None:
    assert open_pages(app.routes) == WITHOUT_A_SESSION


def test_a_changing_route_that_takes_a_viewer_is_found() -> None:
    router = APIRouter()

    @router.post("/things")
    async def add_thing(caller: Viewer) -> None:
        return None

    app = FastAPI()
    app.include_router(router, prefix=PATH)
    assert unchecked(app.routes) == [f"POST {PATH}/things"]


def test_a_changing_route_fastapi_did_not_make_is_found() -> None:
    """Also at the path of the UI itself, not only below it."""

    async def raw(request: Request) -> Response:
        return Response()

    app = FastAPI()
    app.add_route(PATH, raw, methods=["POST"])
    app.add_route(f"{PATH}/raw", raw, methods=["DELETE"])
    app.add_route("/elsewhere", raw, methods=["POST"])
    assert unchecked(app.routes) == [f"POST {PATH}", f"DELETE {PATH}/raw"]


def test_a_part_of_a_page_only_where_allowed() -> None:
    caller = Access("usr_1", "u", [Grant(accounts=["acc_1"], allow=["list_folders"])])
    assert if_allowed(caller, "list_folders", lambda: ["f"], [], "acc_1") == ["f"]
    assert if_allowed(caller, "list_folders", lambda: ["f"], [], "acc_2") == []
    assert if_allowed(caller, "list_users", lambda: 1 / 0, None) is None


def test_the_mail_page_of_an_account() -> None:
    assert mail_url("acc_1") == "/ui/accounts/acc_1/mail"
    at_folder = "/ui/accounts/acc_1/mail?folder=INBOX%2FSub"
    assert mail_url("acc_1", "INBOX/Sub") == at_folder
