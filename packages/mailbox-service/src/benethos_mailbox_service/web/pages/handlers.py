"""What the UI answers to the errors a page raises: to the sign-in, to
the change of a password, back to a form, or a page that says a form
expired."""

from __future__ import annotations

import inspect
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse, Response

from ...errors import MailboxServiceError
from .deps import CsrfRefusedError
from .errors import error_page
from .forms import FormFailedError
from .session import (
    COOKIE,
    NOTICE_ENDED,
    PASSWORD_PAGE,
    PATH,
    PasswordChangeRequiredError,
    SignInRequiredError,
    is_reload,
)
from .templates import back, redirect_to


async def sign_in_required(request: Request, _: SignInRequiredError) -> Response:
    """To the sign-in page, and after it back to the page asked for, with
    its query. A form that was posted cannot be repeated by a redirect,
    so after a POST the sign-in lands on the start page. A session the
    browser still names but the service no longer knows has ended: the
    sign-in page says so, once, and the browser forgets it."""
    query = []
    if request.method == "GET":
        page = request.url.path
        if request.url.query:
            page += f"?{request.url.query}"
        query.append(f"next={quote(page, safe='/')}")
    ended = bool(request.cookies.get(COOKIE))
    if ended:
        query.append(f"notice={NOTICE_ENDED}")
    target = f"{PATH}/login" + (f"?{'&'.join(query)}" if query else "")
    response = redirect_to(request, target)
    if ended:
        response.delete_cookie(COOKIE, path=PATH)
    return response


# Where a page was asked for while the password must be changed first.
OWN_PASSWORD_FIRST = "Choose a password of your own first."


async def password_change_required(
    request: Request, _: PasswordChangeRequiredError
) -> Response:
    """A password someone else set is changed before anything else. A
    page asked for says so, a part that reloads itself does not."""
    if not is_reload(request):
        return back(request, PASSWORD_PAGE, error=OWN_PASSWORD_FIRST)
    return redirect_to(request, PASSWORD_PAGE)


async def form_failed(request: Request, exc: FormFailedError) -> Response:
    # A page shown again marks the field the error belongs to.
    request.state.err_field = exc.field
    if exc.again is not None:
        try:
            page = exc.again(exc.error)
            return await page if inspect.isawaitable(page) else page
        except MailboxServiceError:
            pass  # the page itself is gone: back with the message
    return back(
        request,
        exc.path,
        error=exc.error,
        dialog=exc.dialog,
        first=exc.first,
        field=exc.field,
        name=exc.name,
    )


async def csrf_refused(request: Request, _: CsrfRefusedError) -> HTMLResponse:
    return error_page(
        request,
        403,
        "This form is no longer valid. Reload the page and try again.",
        title="Form expired",
    )
