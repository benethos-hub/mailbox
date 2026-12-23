"""Web layer: HTTP and nothing else.

Two front ends on one domain: ``api`` serves the JSON API under ``/v1``
(and ``/health``), ``pages`` the configuration UI under ``/ui``. Both check
input, call the domain and answer. Neither decides what a caller may do.
FastAPI is imported here and nowhere below. May import ``domain`` and
``data``.

This module only puts the two together, and sends an error to the front
end whose request failed: a page for the UI, the error envelope for the
API. A failure nobody expected as well, with ``500``.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException

from benethos_mailbox_common.log import redact

from ..domain.activity import http as said
from ..domain.activity import someone
from ..domain.mailbox import LINK_GONE
from ..errors import MailboxServiceError, NotFoundError, RateLimitedError
from . import api, pages
from .api.deps import CallerRefusedError
from .api.errors import api_error, error_response, http_error, validation_error
from .errors import retry_after, status_of
from .limits import BodyLimit, Credential, RequestLimit, RequestLimits
from .pages.errors import error_page
from .pages.session import carries_session
from .responses import NoSniff, Unexpected
from .state import OneState, app_services
from .urls import LINKS, client_address, logged_path

# What a failure nobody expected answers: no word of the failure, which
# the log holds with its traceback.
UNEXPECTED = "The service failed unexpectedly. Its log holds the details."


def install(app: FastAPI) -> None:
    # Innermost: a request holds one state of the settings, for the API
    # and the pages alike.
    app.add_middleware(OneState)
    # Added next, so it runs inside every other: its answer carries the
    # headers of the UI and of every answer.
    app.add_middleware(Unexpected, answer=_unexpected)
    api.install(app)
    pages.install(app)
    app.state.request_limits = RequestLimits.of(app_services(app).settings.live)
    app.add_middleware(BodyLimit, unknown=_unknown)
    # Added after BodyLimit, so it runs before it: a refused request is
    # not read.
    app.add_middleware(RequestLimit, credential=_credential, refuse=_answer)
    # Added after both limits, so their refusals carry the headers as well:
    # those of a page under /ui, and nosniff everywhere.
    pages.add_headers(app)
    app.add_middleware(NoSniff)

    @app.exception_handler(MailboxServiceError)
    async def _domain_error(request: Request, exc: MailboxServiceError) -> Response:
        return _answer(request, exc)

    @app.exception_handler(HTTPException)
    async def _http_error(request: Request, exc: HTTPException) -> Response:
        if isinstance(exc, CallerRefusedError):
            if isinstance(exc.error, MailboxServiceError):
                return _answer(request, exc.error)
            raise exc.error
        if pages.owns(request):
            # An address of the UI that only takes a form is no page to
            # read: it answers as any page that does not exist.
            if exc.status_code == 405 and request.method in ("GET", "HEAD"):
                return error_page(request, 404, "Not Found")
            return error_page(request, exc.status_code, str(exc.detail))
        return http_error(exc)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> Response:
        if pages.owns(request):
            return error_page(
                request,
                400,
                "Some fields were missing or not valid. Go back and check them.",
                title="Incomplete form",
            )
        return validation_error(exc)


def _unknown(request: Request) -> bool:
    """Whether a request to the UI comes from nobody it knows: a step of
    a sign-in, and a form without a known session. The framework reads
    the fields of a form before the page asks for the session."""
    return pages.owns(request) and (
        pages.signs_in(request) or not carries_session(request)
    )


def _answer(request: Request, exc: MailboxServiceError) -> Response:
    """A domain error as the front end of the request answers it. On the
    route of a link the limit on requests answers as a link that does not
    hold: its refusals are all alike."""
    if request.url.path.startswith(LINKS) and isinstance(exc, RateLimitedError):
        return api_error(NotFoundError(LINK_GONE))
    if not pages.owns(request):
        return api_error(exc)
    page = error_page(request, status_of(exc), redact.redact(exc.message))
    wait = retry_after(exc)
    if wait is not None:
        page.headers["Retry-After"] = str(wait)
    return page


def _unexpected(request: Request, exc: Exception) -> Response:
    """A failure no handler answered: a bug. Logged once as an error with
    its traceback, and answered by the front end of the request."""
    app_services(request.app).activity.record(
        said.RequestFailed(
            by=someone(client_address(request)),
            path=logged_path(request.url.path),
            error=exc,
        )
    )
    if pages.owns(request):
        return error_page(request, 500, UNEXPECTED)
    return error_response(500, "internal_error", UNEXPECTED)


def _credential(request: Request) -> Credential:
    """What a request carries: a session of the UI the service knows, or
    any Authorization header under the API's prefix, where every route
    checks it and counts it where it is valid. The route of a link checks
    none, so a request there counts against its address at once, and so
    does a step of a sign-in, which never reads the session it carries.
    A file a page loads without a session counts against a limit of its
    own, so the files of a sign-in's pages leave its steps their tries."""
    if request.url.path.startswith(LINKS) or pages.signs_in(request):
        return Credential.NONE
    if pages.owns(request):
        if carries_session(request):
            return Credential.KNOWN
        return Credential.FILE if pages.is_file(request) else Credential.NONE
    if request.url.path.startswith(f"{api.PREFIX}/") and (
        "authorization" in request.headers
    ):
        return Credential.CLAIMED
    return Credential.NONE
