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
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from benethos_mailbox_common.values import secret

from ..logbook import process, record
from ..records import MessageRef
from ..store import STATES, Narrowed, Position
from ..store import instances as sources
from . import days, listing, overview, security, views
from .templates import STATIC_DIR, render

__all__ = ["Cockpit", "make_app"]

STATIC = "/static"
# The newest results an instance shows, and the most it shows.
LIMIT = 50
MAX_LIMIT = 200
# Who made a decision, as the filter of a list names it.
BY = {"baseline": "the rules", "model": "the model"}
# Where the list of an instance starts on its page.
RESULTS = "#results"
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

    places: tuple[sources.Source, ...]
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


def _file(request: Request, name: str) -> sources.Instance:
    found = sources.find(_cockpit(request).places, name)
    if found is None:
        raise HTTPException(404)
    return found


async def first(request: Request, session: Viewer) -> HTMLResponse:
    """The overview: what needs the owner over the last seven days."""
    cockpit = _cockpit(request)
    files = sources.every(cockpit.places)
    shown = await overview.page(files, cockpit.mailbox, cockpit.now(), cockpit.zone)
    return render(
        request,
        "pages/overview.html",
        page=shown,
        named=cockpit.mailbox is not None and not shown.unanswered,
        nav="overview",
        session=session,
    )


async def agents(request: Request, session: Viewer) -> HTMLResponse:
    """The table of the instances."""
    cockpit = _cockpit(request)
    now = cockpit.now()
    rows = [views.row(file, now) for file in sources.every(cockpit.places)]
    return render(
        request, "pages/agents.html", rows=rows, nav="agents", session=session
    )


async def day(request: Request, session: Viewer, name: str) -> HTMLResponse:
    """The page of one day in the cockpit's time zone, ``YYYY-MM-DD``. A
    day after today has nothing to show and is not valid."""
    cockpit = _cockpit(request)
    now = cockpit.now()
    found = days.day_of(name)
    if found is None or found > now.astimezone(cockpit.zone).date():
        raise HTTPException(400)
    files = sources.every(cockpit.places)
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
    return _to(f"/days/{cockpit.now().astimezone(cockpit.zone).date()}")


def _given(value: str | None) -> str | None:
    """A value of the address, none when it is empty, as a form sends a
    choice left open."""
    return value or None


def _narrowed(
    state: str | None,
    keyword: str | None,
    label: str | None,
    by: str | None,
    before: str | None,
) -> Narrowed:
    """What the address narrows the list by, every value checked. One that
    does not fit answers 400. A keyword and a label are checked against the
    state when it is read. The keyword :data:`listing.NO_KEYWORD` asks for
    the messages without one."""
    if (state is not None and state not in STATES) or (by is not None and by not in BY):
        raise HTTPException(400)
    try:
        position = None if before is None else listing.position_of(before)
    except ValueError:
        raise HTTPException(400) from None
    return Narrowed(
        state=state,
        keyword=None if keyword == listing.NO_KEYWORD else keyword,
        no_keyword=keyword == listing.NO_KEYWORD,
        label=label,
        source="model" if by == "model" else "baseline" if by else None,
        before=position,
    )


def _address(name: str, narrowed: Narrowed, limit: int, before: Position | None) -> str:
    """The address of the list of ``name`` with the filters of ``narrowed``,
    the limit when it is not the default, and the position ``before``. It
    leads to the results, below the profile and the counts."""
    given = (
        ("state", narrowed.state),
        ("keyword", listing.NO_KEYWORD if narrowed.no_keyword else narrowed.keyword),
        ("label", narrowed.label),
        ("by", narrowed.source),
        ("limit", str(limit) if limit != LIMIT else None),
        ("before", listing.token_of(before) if before is not None else None),
    )
    pairs = [(key, value) for key, value in given if value is not None]
    query = f"?{urlencode(pairs)}" if pairs else ""
    return f"/agents/{name}{query}{RESULTS}"


async def instance(  # noqa: PLR0913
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
    narrowed = _narrowed(
        _given(state),
        _given(keyword),
        _given(label),
        _given(by),
        _given(before),
    )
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


def _instance_page(  # noqa: PLR0913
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
        older=_address(row.link, narrowed, limit, older) if older else None,
        newest=_address(row.link, narrowed, limit, None) if narrowed.before else None,
        every=_address(row.link, Narrowed(), LIMIT, None),
        named=_cockpit(request).mailbox is not None and not found.unanswered,
        unanswered=found.unanswered,
        nav="agents",
        session=session,
    )


async def message(
    request: Request, session: Viewer, name: str, account_id: str, message_id: str
) -> HTMLResponse:
    cockpit = _cockpit(request)
    file = _file(request, name)
    row = views.row(file, cockpit.now())
    if row.problem is not None:
        raise HTTPException(404)
    ref = MessageRef(account_id=account_id, message_id=message_id)
    try:
        found = await views.message(file, ref, cockpit.mailbox)
    except views.UNREADABLE as exc:
        failed = views.unreadable(row, exc)
        return _instance_page(request, session, failed, views.Results(()), Narrowed())
    if found is None:
        raise HTTPException(404)
    return render(
        request,
        "pages/message.html",
        row=row,
        detail=found,
        named=cockpit.mailbox is not None and not found.unanswered,
        in_service=_in_service(cockpit.service_ui, ref),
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
    return _login(request, NOTICES.get(notice or ""))


def _login(request: Request, notice: str | None, status_code: int = 200) -> Response:
    nonce = secret.token(secret.SHORT)
    response = render(
        request, "pages/login.html", status_code=status_code, nonce=nonce, notice=notice
    )
    _cookie(request, response, security.LOGIN_COOKIE, nonce)
    return response


async def login(
    request: Request,
    given: Annotated[str, Form(alias="secret")] = "",
    nonce: Annotated[str, Form()] = "",
) -> Response:
    cockpit = _cockpit(request)
    now, source = cockpit.now(), _source(request)
    wait = cockpit.throttle.wait(source, now)
    if wait:
        minutes = max(1, -(-wait // 60))
        notice = f"Too many failed attempts. Try again in {minutes} minutes."
        response = _login(request, notice, status_code=429)
        response.headers["retry-after"] = str(wait)
        return response
    expected = request.cookies.get(security.LOGIN_COOKIE) or ""
    if not expected or not secret.same(nonce, expected):
        return _to("/login?notice=expired")
    if not secret.same(given, cockpit.secret):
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
