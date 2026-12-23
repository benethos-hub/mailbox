"""The JSON API: ``/health`` open, everything else under ``/v1``, the
OpenAPI document among it, and ``/docs``, which leads to the
documentation page of the UI.

``routes`` holds one router per resource, ``schemas`` the shapes that
exist only at the HTTP boundary, ``errors`` the mapping from domain errors
to status codes and the envelope, ``deps`` authentication by bearer token
and the services a route needs.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute

from ...domain.rights import permission_of
from . import docs
from .deps import CallerFirst, authenticate
from .errors import ACCOUNT_ERRORS, CALLER_ERRORS, RECORD_ERRORS, SWITCHED_ERRORS
from .routes import (
    accounts,
    audit,
    changes,
    discovery,
    drafts,
    folders,
    health,
    links,
    mailbox,
    messages,
    metrics,
    oauth,
    outbox,
    sending,
    settings,
    status,
    users,
    webhooks,
)

PREFIX = "/v1"


def install(app: FastAPI) -> None:
    """Mount every router, each with the errors its routes can answer.

    Every ``/v1`` route gets its right from the catalogue as ``x-permission``.
    A route missing from the catalogue stops the app from starting. The
    route of a link takes no token: its secret is the credential.
    """
    app.include_router(health.router)
    app.include_router(docs.router)
    # Before a body is read, and the route takes the caller found then.
    app.add_middleware(CallerFirst, prefix=PREFIX)
    # Every /v1 route authenticates, even one that does not use the caller.
    protected = [Depends(authenticate)]
    # The document is not in itself, so it takes no right: any token.
    app.include_router(docs.document_router, prefix=PREFIX, dependencies=protected)
    for router, errors in (
        (users.caller_router, CALLER_ERRORS),
        (health.caller_router, CALLER_ERRORS),
        (users.router, RECORD_ERRORS),
        (accounts.router, ACCOUNT_ERRORS),
        (discovery.router, ACCOUNT_ERRORS),
        (oauth.router, ACCOUNT_ERRORS),
        (messages.router, ACCOUNT_ERRORS),
        # One account's mail, in the order of the OpenAPI document: the
        # messages stand before sending and again after the drafts.
        (folders.router, ACCOUNT_ERRORS),
        (mailbox.router, ACCOUNT_ERRORS),
        (sending.router, ACCOUNT_ERRORS),
        (changes.router, ACCOUNT_ERRORS),
        (drafts.router, ACCOUNT_ERRORS),
        (mailbox.after_drafts, ACCOUNT_ERRORS),
        (outbox.router, ACCOUNT_ERRORS),
        (webhooks.router, RECORD_ERRORS),
        (audit.router, RECORD_ERRORS),
        (status.router, CALLER_ERRORS),
        (settings.router, CALLER_ERRORS),
        (metrics.router, SWITCHED_ERRORS),
    ):
        for route in router.routes:
            if isinstance(route, APIRoute):
                _declare_permission(route)
        app.include_router(
            router, prefix=PREFIX, dependencies=protected, responses=errors
        )
    for route in links.router.routes:
        if isinstance(route, APIRoute):
            _declare_permission(route)
    app.include_router(links.router, prefix=PREFIX)


def _declare_permission(route: APIRoute) -> None:
    permission = permission_of(route.name)
    if permission is None:
        raise RuntimeError(
            f"route {route.name} has no entry in the permission catalogue"
        )
    route.openapi_extra = {**(route.openapi_extra or {}), "x-permission": permission}
