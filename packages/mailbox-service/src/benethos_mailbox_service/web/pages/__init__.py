"""The configuration UI under ``/ui`` (CONCEPT 1): server-rendered pages.

A page calls the domain directly, as a route does, and so goes through the
same rights checks. It is not a client of the API over HTTP. The pages stay
out of the OpenAPI document. ``routes`` holds one module per area, each
with a ``router``. ``deps`` holds who is signed in and the CSRF check,
``session`` the sessions, ``templates`` rendering, ``errors`` the error
page.

Recipe for a page: ``routes/<area>.py`` with its routes, a template in
``templates/pages/``, the router added to ``AREAS`` below. Forms post,
and answer with a 303 to a page (Post/Redirect/Get). What a view shows
lives in its URL.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import FastAPI, Request

from ..state import app_services
from . import handlers
from .deps import CsrfRefusedError
from .files import Files
from .forms import FormFailedError
from .routes import (
    accounts,
    attach_urls,
    audit,
    compose,
    connect,
    docs,
    drafts,
    factor,
    folders,
    home,
    login,
    mail,
    messages,
    oauth,
    outbox,
    passkeys,
    role_loads,
    roles,
    sends,
    system,
    time_zone,
    tokens,
    totp,
    user_about,
    users,
    webhooks,
)
from .security import Security, security_headers
from .session import (
    PATH,
    PasswordChangeRequiredError,
    SessionStore,
    SignInRequiredError,
)
from .templates import STATIC_DIR

AREAS = (
    login,
    home,
    accounts,
    mail,
    messages,
    folders,
    compose,
    drafts,
    outbox,
    sends,
    oauth,
    system,
    audit,
    users,
    tokens,
    factor,
    totp,
    passkeys,
    time_zone,
    attach_urls,
    user_about,
    role_loads,
    roles,
    webhooks,
    docs,
)


STATIC = f"{PATH}/static"
# Where the files a page loads are served: its stylesheets, scripts and
# images, and those of the page of the API's documentation.
FILES = (STATIC, f"{PATH}{docs.FILES}")


def owns(request: Request) -> bool:
    """Whether the request is one for the UI."""
    return request.url.path.startswith(PATH)


def is_file(request: Request) -> bool:
    """Whether the request asks for a file a page loads."""
    path = request.url.path
    return any(path.startswith(f"{prefix}/") for prefix in FILES)


def signs_in(request: Request) -> bool:
    """Whether the request is a step of a sign-in: the password, the
    second factor, the provider's way back to connect an account, or the
    authorization server's way to the sign-in and the consent of an app.
    None of them reads the session, so none counts against one."""
    path = request.url.path
    return (
        path.startswith(f"{PATH}/login")
        or path in (f"{PATH}/connect/login", f"{PATH}/connect/consent")
        or (path.startswith(f"{PATH}/oauth/") and path.endswith("/callback"))
    )


def install(app: FastAPI) -> None:
    live = app_services(app).settings.live
    app.state.ui_sessions = SessionStore(
        idle=lambda: timedelta(hours=live.current().session_idle_hours),
        max_age=lambda: timedelta(hours=live.current().session_max_hours),
        per_user=lambda: live.current().sessions_per_user,
        shown_once=lambda: timedelta(minutes=live.current().shown_once_minutes),
    )
    app.mount(STATIC, Files(directory=STATIC_DIR), name="ui-static")
    for area in AREAS:
        app.include_router(area.router, prefix=PATH, include_in_schema=False)
    if app_services(app).connect is not None:
        app.include_router(connect.router, prefix=PATH, include_in_schema=False)

    app.exception_handler(SignInRequiredError)(handlers.sign_in_required)
    app.exception_handler(PasswordChangeRequiredError)(
        handlers.password_change_required
    )
    app.exception_handler(FormFailedError)(handlers.form_failed)
    app.exception_handler(CsrfRefusedError)(handlers.csrf_refused)


def secure(app: FastAPI) -> None:
    """The security headers on every answer under ``/ui``. Added outside
    of every middleware that answers by itself."""
    hosts = app_services(app).oauth.sign_in_hosts()
    app.add_middleware(
        Security,
        headers=security_headers(hosts),
        static=FILES,
    )
