"""Connecting an account by OAuth: off to the provider, and back, or with
a code the person enters at the provider.

The session cookie is ``SameSite=Strict``, so the browser leaves it out
when the provider sends it back. ``callback`` therefore needs no session:
it only bounces the browser on to ``finish``, a navigation from this site
that carries the cookie again. ``finish`` needs the session. The sign-in's
``state`` belongs to the user who started it, so a code slipped to someone
else is refused.

A sign-in with a code shows the code on a page of its own, a GET, so a
reload starts no second sign-in. It asks the domain every few seconds,
by htmx, whether the person signed in. **Check now** does the same
without script.
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from benethos_mailbox_common.log import redact

from ....data.models import Account, ProviderType
from ....domain.accounts import DeviceSignIn, SignInStart
from ....errors import MailboxServiceError
from ...services import OAuth
from ...urls import oauth_callback
from ..deps import Actor, Viewer
from ..forms import FormFailedError, failing, text_of
from ..refusals import in_page_words
from ..session import show_once
from ..templates import back, is_htmx, leave, local_path, render, signs_in_at

router = APIRouter()

NEW = "/ui/accounts/new"
# Without the word of the address, which any link can write.
UNKNOWN = "Unknown provider."
# The address of a sign-in for a new account that failed, kept for the
# connect page: never in a URL, so it stays out of the access log.
CONNECT_ADDRESS = "connect_address"


def connected(account: Account, again: bool) -> str:
    """What a sign-in says when it is done, by either way."""
    return f"{account.email} {'signed in again' if again else 'connected'}."


def _began_at(start: SignInStart | None) -> str:
    """Where a sign-in that fails goes back to: the account it signs in
    again, the connect page for a new one, the list for one unknown."""
    if start is None:
        return "/ui/accounts"
    return f"/ui/accounts/{start.account_id}" if start.account_id else NEW


def _keep_address(request: Request, start: SignInStart | None) -> None:
    """The address of a new account's sign-in that failed, for the field
    of the connect page."""
    if start is not None and start.account_id is None and start.address:
        show_once(request, CONNECT_ADDRESS, start.address)


def _provider(value: str) -> ProviderType | None:
    try:
        return ProviderType(value)
    except ValueError:
        return None


@router.post("/oauth/{provider}/start")
async def start(
    request: Request, caller: Actor, provider: str, oauth: OAuth
) -> Response:
    form = await request.form()
    account_id = text_of(form, "account_id", strip=False) or None
    fallback = f"/ui/accounts/{account_id}" if account_id else "/ui/accounts/new"
    here = fallback
    kind = _provider(provider)
    if kind is None:
        return back(request, here, error=UNKNOWN)
    with failing(here):
        url = oauth.start(
            caller,
            kind,
            oauth_callback(request, kind),
            account_id=account_id,
            login_hint=text_of(form, "login_hint") or None,
        )
    return RedirectResponse(url, status_code=303)


@router.get("/oauth/{provider}/callback")
async def callback(request: Request, provider: str) -> HTMLResponse:
    """Back from the provider: on to ``finish``, from this site. The
    address is no page for a provider the service does not know: this
    needs no session, so a link must not choose where it leads."""
    if _provider(provider) is None:
        raise HTTPException(404)
    kept = [
        (k, v)
        for k, v in request.query_params.multi_items()
        if k in ("code", "state", "error", "error_description")
    ]
    target = f"/ui/oauth/{provider}/finish?{urlencode(kept)}"
    return render(request, "pages/oauth_bounce.html", page="oauth", target=target)


@router.get("/oauth/{provider}/finish")
async def finish(
    request: Request, caller: Viewer, provider: str, oauth: OAuth
) -> Response:
    query = request.query_params
    kind = _provider(provider)
    state = query.get("state", "")
    if kind is None:
        return back(request, "/ui/accounts", error=UNKNOWN)
    start = oauth.began(caller, state)
    here = _began_at(start)
    name = signs_in_at(kind.value)
    if query.get("error"):
        # The provider's words only for a sign-in this user started: a link
        # with a made-up error must not put text into the UI.
        reason = query.get("error_description") or query["error"]
        if oauth.cancel(caller, state, reason):
            error = f"{name} did not sign in: {reason}"
        else:
            error = f"{name} did not sign in."
        _keep_address(request, start)
        return back(request, here, error=error)
    try:
        with failing(here):
            account = await oauth.finish(caller, kind, state, query.get("code", ""))
    except FormFailedError:
        _keep_address(request, start)
        raise
    again = start is not None and start.account_id is not None
    return back(request, f"/ui/accounts/{account.id}", connected(account, again))


@router.post("/oauth/{provider}/device")
async def device(
    request: Request, caller: Actor, provider: str, oauth: OAuth
) -> Response:
    """A code to sign in with at the provider, on to the page that shows it."""
    form = await request.form()
    account_id = text_of(form, "account_id", strip=False) or None
    here = f"/ui/accounts/{account_id}" if account_id else "/ui/accounts/new"
    kind = _provider(provider)
    if kind is None:
        return back(request, here, error=UNKNOWN)
    address = text_of(form, "login_hint") or None
    try:
        with failing(here):
            started = await oauth.start_device(
                caller, kind, account_id=account_id, login_hint=address
            )
    except FormFailedError:
        _keep_address(request, SignInStart(account_id, address))
        raise
    return back(request, _device_url(started, here))


@router.get("/oauth/{provider}/device/{sign_in_id}")
async def device_page(
    request: Request, caller: Viewer, provider: str, sign_in_id: str, oauth: OAuth
) -> Response:
    """The code of a sign-in this user started. It starts nothing."""
    here = local_path(request.query_params.get("back"), "/ui/accounts/new")
    kind = _provider(provider)
    if kind is None:
        return back(request, "/ui/accounts", error=UNKNOWN)
    with failing(here):
        started = oauth.device(caller, kind, sign_in_id)
    return render(
        request,
        "pages/oauth_device.html",
        page="accounts",
        sign_in=started,
        provider=started.provider.value,
        here=here,
    )


@router.post("/oauth/{provider}/device/{sign_in_id}")
async def device_check(
    request: Request, caller: Actor, provider: str, sign_in_id: str, oauth: OAuth
) -> Response:
    """Whether the person signed in. By htmx: nothing until then, and on to
    the account once they did."""
    form = await request.form()
    here = local_path(text_of(form, "back", strip=False), "/ui/accounts/new")
    kind = _provider(provider)
    if kind is None:
        return back(request, "/ui/accounts", error=UNKNOWN)
    try:
        account = await oauth.poll_device(caller, kind, sign_in_id)
        if account is None and not is_htmx(request):
            started = oauth.device(caller, kind, sign_in_id)
            error = f"{signs_in_at(kind.value)} has not seen the sign-in yet."
            return back(request, _device_url(started, here), error=error)
    except MailboxServiceError as exc:
        if here == NEW:
            _keep_address(request, SignInStart(None, text_of(form, "login_hint")))
        return leave(
            request,
            back(request, here, error=redact.redact(in_page_words(exc.message))),
        )
    if account is None:
        return Response(status_code=204)
    page = f"/ui/accounts/{account.id}"
    said = connected(account, again=here == page)
    return leave(request, back(request, page, said))


def _device_url(started: DeviceSignIn, here: str) -> str:
    """The page of a sign-in with a code, and where its Cancel leads."""
    return (
        f"/ui/oauth/{started.provider.value}/device/{quote(started.id, safe='')}"
        f"?back={quote(here, safe='')}"
    )
