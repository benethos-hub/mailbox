"""Connected apps (CONCEPT 7.9): the sign-in and the consent an
authorization server hands to the UI. Mounted only while one is set.

The server sends the browser to ``/ui/connect/login`` and
``/ui/connect/consent``. A browser coming from another site sends no
cookie of ``SameSite=Strict``, so both go on from a page of this site,
as the way back from a mail provider does, to ``/ui/connect/sign-in``
and ``/ui/connect/allow``, which read the session. The way on to the
server leaves through a page of its own as well: a form's redirect to
another host would meet the ``form-action`` of the content security
policy, and so would a redirect after the sign-in's form. A refusal of
this service shows its own page and does not follow the address the
server names for it. The challenge stays out of every log line."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from ....domain.connect import Ask, ConnectService, Leave, Missing, Refused
from ....errors import NotFoundError
from ...services import Users, services_of
from ..deps import Actor, Viewer
from ..effective import view_of
from ..forms import text_of
from ..session import PATH
from ..templates import render

router = APIRouter()

PAGE = "connect"


def _service(request: Request) -> ConnectService:
    service = services_of(request).connect
    if service is None:
        raise NotFoundError("no app connects to this service")
    return service


Connect = Annotated[ConnectService, Depends(_service)]


@router.get("/connect/login")
async def login(request: Request, login_challenge: str = "") -> HTMLResponse:
    """From the authorization server: on, from this site."""
    return _bounce(request, "/connect/sign-in", login_challenge=login_challenge)


@router.get("/connect/consent")
async def consent(request: Request, consent_challenge: str = "") -> HTMLResponse:
    """From the authorization server: on, from this site."""
    return _bounce(request, "/connect/allow", consent_challenge=consent_challenge)


@router.get("/connect/sign-in")
async def sign_in(
    request: Request, caller: Viewer, connect: Connect, login_challenge: str = ""
) -> HTMLResponse:
    """An app signs in. Without a session the sign-in of the UI comes
    first and leads back here."""
    return _answer(request, await connect.sign_in(caller, login_challenge))


@router.get("/connect/allow")
async def allow(
    request: Request,
    caller: Viewer,
    connect: Connect,
    users: Users,
    consent_challenge: str = "",
) -> HTMLResponse:
    """The person is asked, unless it allowed the app before."""
    step = await connect.consent(caller, consent_challenge)
    if not isinstance(step, Ask):
        return _answer(request, step)
    rights = users.me(caller)
    return render(
        request,
        "pages/connect_consent.html",
        page=PAGE,
        ask=step,
        challenge=consent_challenge,
        rights=rights,
        view=view_of(rights),
    )


@router.post("/connect/allow")
async def decide(request: Request, caller: Actor, connect: Connect) -> HTMLResponse:
    """Allowed or denied, and on to the app either way."""
    form = await request.form()
    challenge = text_of(form, "consent_challenge", strip=False)
    allow = text_of(form, "decision") == "allow"
    return _answer(request, await connect.decide(caller, challenge, allow))


def _bounce(request: Request, path: str, **query: str) -> HTMLResponse:
    target = f"{PATH}{path}?{urlencode(query)}"
    return render(request, "pages/connect_bounce.html", page=PAGE, target=target)


def _answer(request: Request, step: Leave | Refused | Missing) -> HTMLResponse:
    if isinstance(step, Leave):
        return render(
            request, "pages/connect_leave.html", page=PAGE, target=step.address
        )
    if isinstance(step, Missing):
        return render(
            request,
            "pages/connect_missing.html",
            page=PAGE,
            status_code=403,
            what=step.what,
        )
    return render(
        request,
        "pages/connect_refused.html",
        page=PAGE,
        status_code=403,
        why=step.why,
    )
