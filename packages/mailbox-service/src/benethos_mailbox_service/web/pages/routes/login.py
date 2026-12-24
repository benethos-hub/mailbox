"""Signing in with a user name and a password, and a code of the second
factor where the user has one, out again, and changing the own
password."""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from benethos_mailbox_common.values import secret

from ....domain.auth import SignedIn
from ....errors import (
    CodeWaitError,
    RateLimitedError,
    SetupRequiredError,
    SignInOverError,
    UnauthorizedError,
)
from ...services import Passwords, Status, get_auth
from ...urls import client_address, public_base
from ..deps import Actor, Viewer
from ..forms import failing
from ..navigation import settings_tab
from ..passkeys import (
    Ways,
    answer,
    answered,
    challenge,
    first_way,
    offered,
    ways,
)
from ..refusals import sentence
from ..session import (
    COOKIE,
    NOTICE_ENDED,
    PASSWORD_PAGE,
    PATH,
    Left,
    SessionStore,
    SignInRequiredError,
    current,
    session_of,
    store_of,
)
from ..templates import back, local_path, render
from .factor import SIGNED_OUT

router = APIRouter()

# Ties the sign-in form to this browser, so another site cannot sign it in
# to an account of its own (login CSRF).
LOGIN_COOKIE = "mailbox_ui_login"
# A sign-in whose password was right, waiting for the code.
PENDING_COOKIE = "mailbox_ui_pending"
CODE_PAGE = f"{PATH}/login/code"

# What the sign-in page says after a redirect. Without a session there is
# nowhere to keep a message, so the URL names one of these, never a text.
NOTICES = {
    "expired": "The sign-in form expired. Try again.",
    "invalid": "Wrong user name or password.",
    "throttled": "Too many failed attempts. Try again in {minutes} minutes.",
    "code_expired": "The time for the code ran out. Sign in again.",
    "code_tries": "Too many wrong codes. Sign in again.",
    "password_changed": "The password was changed meanwhile. Sign in again.",
}
NOTICE_SIGNED_OUT = "signed_out"
# The longest wait for a code of the app the code page names, in minutes.
LONGEST_WAIT = 24 * 60


@router.get("/login")
async def login_page(
    request: Request,
    status: Status,
    next: str | None = None,
    notice: str | None = None,
    minutes: int = 1,
) -> Response:
    # It asks the database nothing, so it answers 503 like every route
    # while the database is known away, not a form that cannot sign in.
    status.reachable()
    try:
        current(request)
        return RedirectResponse(local_path(next, PATH), status_code=303)
    except SignInRequiredError:
        pass
    # Back at the sign-in, a pending one is given up.
    store_of(request).drop_pending(request.cookies.get(PENDING_COOKIE))
    nonce = secret.token(secret.SHORT)
    response = render(
        request,
        "pages/login.html",
        page="login",
        nonce=nonce,
        next=local_path(next, PATH),
        err=NOTICES.get(notice or "", "").format(minutes=max(1, minutes)) or None,
        # No user yet: the page shows the command to make the first one.
        setup=notice == "setup",
        msg="Signed out." if notice == NOTICE_SIGNED_OUT else None,
        note="Your session ended. Sign in again." if notice == NOTICE_ENDED else None,
    )
    _set(response, request, LOGIN_COOKIE, nonce)
    response.delete_cookie(PENDING_COOKIE, path=PATH)
    return response


@router.post("/login")
async def login(
    request: Request,
    name: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    nonce: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = PATH,
) -> Response:
    expected = request.cookies.get(LOGIN_COOKIE) or ""
    if not expected or not secret.same(nonce, expected):
        return _to_login("expired", next)
    try:
        signed = await get_auth(request).sign_in(
            name, password, source=client_address(request)
        )
    except RateLimitedError as exc:
        return _throttled(exc, next)
    except SetupRequiredError:
        return _to_login("setup", next)
    except UnauthorizedError:
        return _to_login("invalid", next)
    store = store_of(request)
    # A session the browser held before is ended, never taken over.
    store.drop(request.cookies.get(COOKIE))
    store.drop_pending(request.cookies.get(PENDING_COOKIE))
    if signed.needs_code:
        pending_id = store.begin_pending(signed, local_path(next, PATH))
        response = RedirectResponse(CODE_PAGE, status_code=303)
        _set(response, request, PENDING_COOKIE, pending_id)
        response.delete_cookie(COOKIE, path=PATH)
        response.delete_cookie(LOGIN_COOKIE, path=PATH)
        return response
    return _session(request, store, signed, next)


def _session(
    request: Request, store: SessionStore, signed: SignedIn, next: str
) -> Response:
    """The session of a sign-in that passed every step. A password set by
    someone else is changed first, the page asked for kept until then."""
    target = local_path(next, PATH)
    opened = store.create(signed, after_change=target if signed.must_change else None)
    if opened.ended:
        get_auth(request).sessions_ended(
            signed.user_id,
            source=client_address(request),
            ended=opened.ended,
            limit=store.per_user,
        )
    session_id = opened.id
    response = RedirectResponse(
        PASSWORD_PAGE if signed.must_change else target, status_code=303
    )
    _set(response, request, COOKIE, session_id)
    response.delete_cookie(LOGIN_COOKIE, path=PATH)
    response.delete_cookie(PENDING_COOKIE, path=PATH)
    return response


# --- the code of the second factor --------------------------------------------------


@router.get("/login/code")
async def code_page(
    request: Request, wrong: int = 0, code: str = "", wait: int = 0
) -> Response:
    """``code``: after a wrong code of the app ("app") or a recovery code
    ("recovery"), the page shows that field first. ``wait``: the minutes
    in which no code of the app is taken."""
    pending = store_of(request).pending(request.cookies.get(PENDING_COOKIE))
    if pending is None:
        return _to_login("code_expired")
    begun = challenge(request, pending.user_id)
    pending.challenge = begun.challenge if begun else None
    methods = ways(request, pending.user_id, begun.options if begun else None)
    return render(
        request,
        "pages/login_code.html",
        page="login",
        nonce=pending.csrf,
        err=sentence(CodeWaitError(min(wait, LONGEST_WAIT) * 60).message)
        if wait > 0
        else (_wrong_words(methods) if wrong else None),
        ways=methods,
        first=_FIRST.get(code),
        cancel=_login_url(pending.next, {}),
    )


@router.post("/login/code")
async def sign_in_with_code(
    request: Request,
    code: Annotated[str, Form()] = "",
    nonce: Annotated[str, Form()] = "",
    passkey: Annotated[str, Form()] = "",
) -> Response:
    """The code of the app, a passkey, or a recovery code. A wrong one
    comes back to this page, the last try back to the sign-in."""
    store = store_of(request)
    pending_id = request.cookies.get(PENDING_COOKIE) or ""
    pending = store.pending(pending_id)
    if pending is None:
        return _to_login("code_expired")
    if not secret.same(nonce, pending.csrf):
        return _to_login("code_expired", pending.next)
    kept, pending.challenge = pending.challenge, None
    try:
        signed = get_auth(request).sign_in_with_code(
            pending.user_id,
            code,
            source=client_address(request),
            stamp=pending.stamp,
            answer=answer(request, kept, passkey),
        )
    except CodeWaitError as exc:
        # The sign-in stays: another second step passes.
        minutes = max(1, -(-exc.retry_after // 60))
        where = f"{CODE_PAGE}?wait={minutes}&code=recovery"
        return RedirectResponse(where, status_code=303)
    except RateLimitedError as exc:
        store.drop_pending(pending_id)
        return _throttled(exc, pending.next)
    except SignInOverError:
        store.drop_pending(pending_id)
        return _to_login("password_changed", pending.next)
    except UnauthorizedError:
        if store.missed(pending_id):
            return RedirectResponse(_wrong(code, passkey), status_code=303)
        return _to_login("code_tries", pending.next)
    store.drop_pending(pending_id)
    return _session(request, store, signed, pending.next)


def _throttled(exc: RateLimitedError, next: str) -> Response:
    """Back to the sign-in, with the whole minutes to wait, at least one."""
    return _to_login("throttled", next, minutes=max(1, -(-exc.retry_after // 60)))


# The method a wrong code came by, shown first again on the code page,
# by the word of its address.
_FIRST = {"app": "totp", "recovery": "recovery"}


def _wrong_words(methods: Ways) -> str:
    """What the code page says after a wrong try, by the methods it has a
    field or a button for. Every user has recovery codes."""
    passkey = methods.options is not None
    if methods.totp and passkey:
        tries = "the newest code of the app, a passkey, or a recovery code"
    elif methods.totp:
        tries = "the newest code of the app, or a recovery code"
    elif passkey:
        tries = "the passkey again, or a recovery code"
    else:
        tries = "a recovery code"
    return f"Wrong code{' or passkey' if passkey else ''}. Try {tries}."


def _wrong(code: str, passkey: str) -> str:
    """The code page after a wrong try. A code sent shows its field first
    again (``first_way``)."""
    way = first_way(code, passkey)
    if way is None:
        return f"{CODE_PAGE}?wrong=1"
    kind = next(word for word, named in _FIRST.items() if named == way)
    return f"{CODE_PAGE}?wrong=1&code={kind}"


def _to_login(notice: str, next: str = PATH, **values: int) -> Response:
    query = {"notice": notice, **values}
    return RedirectResponse(_login_url(next, query), status_code=303)


def _login_url(next: str, query: dict[str, Any]) -> str:
    """The sign-in, which goes on to ``next`` after it, unless that is the
    start anyway."""
    page = local_path(next, PATH)
    asked = urlencode({**query, **({"next": page} if page != PATH else {})})
    return f"{PATH}/login" + (f"?{asked}" if asked else "")


def _set(response: Response, request: Request, name: str, value: str) -> None:
    """A cookie of the UI: scripts cannot read it, other sites cannot send
    it, and it goes over HTTPS alone where the request came so or the
    public address is https (decided 2026-12-22): a proxy the service does
    not name hides the first."""
    at_home = public_base(request).startswith("https://")
    response.set_cookie(
        name,
        value,
        httponly=True,
        samesite="strict",
        path=PATH,
        secure=at_home or request.url.scheme == "https",
    )


@router.post("/logout")
async def logout(request: Request, caller: Actor) -> Response:
    store_of(request).drop(request.cookies.get(COOKIE))
    get_auth(request).sign_out(caller)
    response = _to_login(NOTICE_SIGNED_OUT)
    response.delete_cookie(COOKIE, path=PATH)
    return response


# --- the own password -------------------------------------------------------------


@router.get("/password")
async def password_page(
    request: Request, caller: Viewer, passwords: Passwords
) -> HTMLResponse:
    session = current(request).session
    needs_code = passwords.needs_code(caller)
    return render(
        request,
        "pages/password.html",
        page="password",
        must_change=session.must_change,
        needs_code=needs_code,
        ways=offered(request, caller.user_id) if needs_code else None,
    )


@router.post("/password")
async def change_password(
    request: Request,
    caller: Actor,
    passwords: Passwords,
    current_password: Annotated[str, Form()] = "",
    new_password: Annotated[str, Form()] = "",
    repeat_password: Annotated[str, Form()] = "",
    code: Annotated[str, Form()] = "",
    passkey: Annotated[str, Form()] = "",
    back_to: Annotated[str, Form(alias="back")] = "",
) -> Response:
    # From the tab Settings of the own page the post returns there.
    here = settings_tab(caller.user_id) if back_to == "settings" else PASSWORD_PAGE
    if new_password != repeat_password:
        differ = "The two new passwords differ."
        return back(request, here, left=Left(error=differ, field="repeat_password"))
    proof = answered(request, passkey)
    # A refused proof opens no dialog again (decided 2026-12-22): the new
    # password is never sent back, so it is typed anew first.
    first = first_way(code, passkey)
    with failing(here, first=first, field="current_password"):
        stamp = await passwords.change_password(
            caller, current_password, new_password, code, proof
        )
    # This session carries on with the new password. Every other session
    # of the user ends at its next request. Taken from the request, since
    # checking it again with the old stamp would end it too.
    session = session_of(request)
    session.stamp = stamp
    session.must_change = False
    # After a change that was owed, on to the page asked for at the sign-in.
    after, session.after_change = session.after_change, None
    done = here if back_to == "settings" else (after or PATH)
    return back(request, done, f"Password changed. {SIGNED_OUT}")
