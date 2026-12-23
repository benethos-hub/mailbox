"""The app of the cockpit: its pages, the sign-in with its secret, and
the headers on every answer.

Each page reads the states anew. A page never takes a word of its
address into its text: a notice is chosen by a key from a fixed list,
and an instance by a name among those the sources found.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, tzinfo
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from benethos_mailbox_common.times import clock as zone_days
from benethos_mailbox_common.values import secret

from ..logbook import process, record
from ..records import MessageRef
from ..store import STATES, Narrowed, instances
from . import days, listing, overview, security, views
from .addresses import (
    BY,
    LIMIT,
    MAX_LIMIT,
    filters_of,
    given,
    list_address,
    message_address,
    narrowed_of,
)
from .templates import STATIC_DIR, render

__all__ = ["Cockpit", "make_app"]

STATIC = "/static"
# The page of a mail in the UI of the mailbox service.
SERVICE_MAIL = "/ui/accounts/{account_id}/mail/{message_id}"
SEE_OTHER = 303

# What the sign-in page may say, by the key in its address.
NOTICES = {
    "wrong": "That secret is not the one of this cockpit.",
    "expired": "The form was too old. Sign in again.",
    "out": "You are signed out.",
}

# The title and the text of an error page, by its status.
ERRORS = {
    400: ("Not valid", "This address asks for something the cockpit cannot show."),
    403: ("Refused", "This form is no longer valid. Reload the page and try again."),
    404: ("Not found", "There is nothing at this address."),
    405: ("Not allowed", "This address does not take that kind of request."),
}


class _SignInRequiredError(Exception):
    """No session: the page sends the browser to the sign-in."""


@dataclass
class Cockpit:
    """What the pages read: the sources of the instances, the secret to
    sign in with, the mailbox service when it is set, the clock, the
    owner's time zone, in which a day starts at midnight, and the address
    of the mailbox service in the owner's browser, when it is set."""

    places: tuple[instances.Source, ...]
    secret: str
    mailbox: views.MailboxFactory | None
    now: Callable[[], datetime]
    sessions: security.Sessions = field(default_factory=security.Sessions)
    throttle: security.Throttle = field(default_factory=security.Throttle)
    zone: tzinfo = UTC
    service_ui: str | None = None


def _cockpit(request: Request) -> Cockpit:
    found: Cockpit = request.app.state.cockpit
    return found


def _signed_in(request: Request) -> security.Session:
    cockpit = _cockpit(request)
    found = cockpit.sessions.get(request.cookies.get(security.COOKIE), cockpit.now())
    if found is None:
        raise _SignInRequiredError
    return found


Viewer = Annotated[security.Session, Depends(_signed_in)]


def _cookie(request: Request, response: Response, name: str, value: str) -> None:
    response.set_cookie(
        name,
        value,
        httponly=True,
        samesite="strict",
        path="/",
        secure=request.url.scheme == "https",
    )


def _to(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=SEE_OTHER)


def _source(request: Request) -> str:
    return request.client.host if request.client is not None else ""


def _file(request: Request, name: str) -> instances.Instance:
    found = instances.find(_cockpit(request).places, name)
    if found is None:
        raise HTTPException(404)
    return found


async def first(request: Request, session: Viewer) -> HTMLResponse:
    """The overview: what needs the owner over the last seven days."""
    cockpit = _cockpit(request)
    files = instances.every(cockpit.places)
    shown = await overview.page(files, cockpit.mailbox, cockpit.now(), cockpit.zone)
    return render(
        request,
        "pages/overview.html",
        page=shown,
        days=overview.DAYS,
        named=cockpit.mailbox is not None and not shown.unanswered,
        nav="overview",
        session=session,
    )


async def agents(request: Request, session: Viewer) -> HTMLResponse:
    """The table of the instances."""
    cockpit = _cockpit(request)
    now = cockpit.now()
    rows = [views.row(file, now) for file in instances.every(cockpit.places)]
    return render(
        request,
        "pages/agents.html",
        rows=rows,
        hours=views.label_hours(),
        nav="agents",
        session=session,
    )


async def day(request: Request, session: Viewer, name: str) -> HTMLResponse:
    """The page of one day in the cockpit's time zone, ``YYYY-MM-DD``. A
    day after today has nothing to show and is not valid."""
    cockpit = _cockpit(request)
    now = cockpit.now()
    found = days.day_of(name)
    if found is None or found > zone_days.day_in(now, cockpit.zone):
        raise HTTPException(400)
    files = instances.every(cockpit.places)
    shown = await days.page(files, cockpit.mailbox, found, now, cockpit.zone)
    return render(
        request,
        "pages/day.html",
        page=shown,
        named=cockpit.mailbox is not None and not shown.unanswered,
        nav="days",
        session=session,
    )


async def today(request: Request, session: Viewer) -> Response:
    """The page of today, in the cockpit's time zone."""
    cockpit = _cockpit(request)
    return _to(f"/days/{zone_days.day_in(cockpit.now(), cockpit.zone)}")


async def instance(
    request: Request,
    session: Viewer,
    name: str,
    limit: int = LIMIT,
    state: str | None = None,
    keyword: str | None = None,
    label: str | None = None,
    by: str | None = None,
    before: str | None = None,
) -> HTMLResponse:
    try:
        narrowed = narrowed_of(
            given(state), given(keyword), given(label), given(by), given(before)
        )
    except ValueError:
        raise HTTPException(400) from None
    cockpit = _cockpit(request)
    file = _file(request, name)
    row = views.row(file, cockpit.now())
    found = views.Results(())
    shown = min(max(limit, 1), MAX_LIMIT)
    if row.problem is None:
        try:
            found = await listing.results(
                file, cockpit.mailbox, limit=shown, narrowed=narrowed
            )
        except listing.NotAChoiceError:
            raise HTTPException(400) from None
        except views.UNREADABLE as exc:
            row = views.unreadable(row, exc)
    return _instance_page(request, session, row, found, narrowed, shown)


def _instance_page(
    request: Request,
    session: security.Session,
    row: views.Row,
    found: views.Results,
    narrowed: Narrowed,
    limit: int = LIMIT,
) -> HTMLResponse:
    older = found.older
    return render(
        request,
        "pages/instance.html",
        row=row,
        hours=views.label_hours(),
        results=found.items,
        with_fields=found.fields,
        chosen=narrowed,
        filtered=replace(narrowed, before=None) != Narrowed(),
        count=found.count,
        keywords=found.keywords,
        without=found.without,
        no_keyword=listing.NO_KEYWORD,
        labels=found.labels,
        states=STATES,
        by=BY,
        limit=limit,
        default_limit=LIMIT,
        older=list_address(row.link, narrowed, limit, older) if older else None,
        newest=(
            list_address(row.link, narrowed, limit, None) if narrowed.before else None
        ),
        every=list_address(row.link, Narrowed(), LIMIT, None),
        filters=filters_of(narrowed),
        named=_cockpit(request).mailbox is not None and not found.unanswered,
        asked=found,
        nav="agents",
        session=session,
    )


async def message(
    request: Request,
    session: Viewer,
    name: str,
    account_id: str,
    message_id: str,
    state: str | None = None,
    keyword: str | None = None,
    label: str | None = None,
    by: str | None = None,
) -> HTMLResponse:
    """The page of a message, with its neighbours within the list the
    address narrows it to, the whole list without a filter."""
    try:
        narrowed = narrowed_of(given(state), given(keyword), given(label), given(by))
    except ValueError:
        raise HTTPException(400) from None
    cockpit = _cockpit(request)
    file = _file(request, name)
    row = views.row(file, cockpit.now())
    if row.problem is not None:
        raise HTTPException(404)
    ref = MessageRef(account_id=account_id, message_id=message_id)
    try:
        found = await views.message(file, ref, cockpit.mailbox)
        near = listing.neighbours(file, ref, narrowed) if found else None
    except listing.NotAChoiceError:
        raise HTTPException(400) from None
    except views.UNREADABLE as exc:
        failed = views.unreadable(row, exc)
        return _instance_page(request, session, failed, views.Results(()), Narrowed())
    if found is None or near is None:
        raise HTTPException(404)
    return render(
        request,
        "pages/message.html",
        row=row,
        detail=found,
        named=cockpit.mailbox is not None and not found.unanswered,
        in_service=_in_service(cockpit.service_ui, ref),
        newer=near.newer and message_address(row.link, near.newer, narrowed),
        older=near.older and message_address(row.link, near.older, narrowed),
        back=list_address(row.link, narrowed, LIMIT, near.start),
        nav="agents",
        session=session,
    )


def _in_service(address: str | None, ref: MessageRef) -> str | None:
    """The page of the mail of ``ref`` in the mailbox service at
    ``address``, none without it."""
    if address is None:
        return None
    return address + SERVICE_MAIL.format(
        account_id=views.link_part(ref.account_id),
        message_id=views.link_part(ref.message_id),
    )


async def login_page(request: Request, notice: str | None = None) -> Response:
    cockpit = _cockpit(request)
    if cockpit.sessions.get(request.cookies.get(security.COOKIE), cockpit.now()):
        return _to("/")
    said = NOTICES.get(notice or "")
    return _login(request, said, failed=notice != "out")


def _login(
    request: Request, notice: str | None, *, failed: bool, status_code: int = 200
) -> Response:
    """The sign-in page with ``notice``, as an error where it ``failed``."""
    nonce = secret.token(secret.SHORT)
    response = render(
        request,
        "pages/login.html",
        status_code=status_code,
        nonce=nonce,
        notice=notice,
        failed=failed,
    )
    _cookie(request, response, security.LOGIN_COOKIE, nonce)
    return response


async def login(
    request: Request,
    secret_given: Annotated[str, Form(alias="secret")] = "",
    nonce: Annotated[str, Form()] = "",
) -> Response:
    cockpit = _cockpit(request)
    now, source = cockpit.now(), _source(request)
    wait = cockpit.throttle.wait(source, now)
    if wait:
        minutes = max(1, -(-wait // 60))
        notice = f"Too many failed attempts. Try again in {minutes} minutes."
        response = _login(request, notice, failed=True, status_code=429)
        response.headers["retry-after"] = str(wait)
        return response
    expected = request.cookies.get(security.LOGIN_COOKIE) or ""
    if not expected or not secret.same(nonce, expected):
        return _to("/login?notice=expired")
    if not secret.same(secret_given, cockpit.secret):
        cockpit.throttle.failed(source, now)
        return _to("/login?notice=wrong")
    cockpit.throttle.succeeded(source)
    session = cockpit.sessions.start(now)
    response = _to("/")
    _cookie(request, response, security.COOKIE, session.id)
    response.delete_cookie(security.LOGIN_COOKIE, path="/")
    return response


async def logout(
    request: Request, session: Viewer, token: Annotated[str, Form()] = ""
) -> Response:
    if not secret.same(token, session.token):
        raise HTTPException(403)
    _cockpit(request).sessions.end(session.id)
    response = _to("/login?notice=out")
    response.delete_cookie(security.COOKIE, path="/")
    return response


def _error(request: Request, status: int) -> HTMLResponse:
    title, text = ERRORS.get(status, ("Error", "The cockpit could not answer."))
    return render(
        request, "pages/error.html", status_code=status, title=title, text=text
    )


async def _http_error(request: Request, exc: Exception) -> Response:
    """An error page for every status of :data:`ERRORS`, also for an
    address no route takes, which the framework below FastAPI answers."""
    return _error(request, int(getattr(exc, "status_code", 500)))


async def _invalid(request: Request, exc: Exception) -> Response:
    return _error(request, 400)


async def _sign_in(request: Request, exc: Exception) -> Response:
    return _to("/login")


def make_app(cockpit: Cockpit) -> FastAPI:
    """The app of the cockpit over ``cockpit``."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cockpit = cockpit
    app.state.zone = cockpit.zone
    app.mount(STATIC, StaticFiles(directory=STATIC_DIR), name="static")
    page: dict[str, Any] = {"response_class": HTMLResponse}
    app.get("/", **page)(first)
    app.get("/agents", **page)(agents)
    app.get("/days", **page)(today)
    app.get("/days/{name}", **page)(day)
    app.get("/agents/{name}", **page)(instance)
    app.get("/agents/{name}/messages/{account_id}/{message_id:path}", **page)(message)
    app.get("/login")(login_page)
    app.post("/login")(login)
    app.post("/logout")(logout)
    for status in ERRORS:
        app.add_exception_handler(status, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid)
    app.add_exception_handler(_SignInRequiredError, _sign_in)

    @app.middleware("http")
    async def _guarded(
        request: Request, call_next: Callable[[Request], Any]
    ) -> Response:
        try:
            response: Response = await call_next(request)
        except Exception as exc:
            # An error page with the headers, never a bare 500. The
            # line names the class alone: the text of an error may
            # quote what a state or a mail holds.
            record(process.CockpitFailed(agent="cockpit", error=exc))
            response = _error(request, 500)
        static = request.url.path.startswith(f"{STATIC}/")
        response.headers.update(security.headers(static))
        return response

    return app
