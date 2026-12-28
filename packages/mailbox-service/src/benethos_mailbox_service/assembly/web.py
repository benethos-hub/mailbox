"""The app: FastAPI on the services, and the OpenAPI document."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute

from .. import __version__, web
from ..config import Settings
from ..data.logbook import LogBook
from ..data.secrets import EnvKeyProvider
from ..web.api import exposition
from ..web.methods import refuse_head
from .domain import build_services
from .lifecycle import serving
from .services import Services


def create_app(
    settings: Settings | None = None,
    services: Services | None = None,
    logbook: LogBook | None = None,
    settings_file: Path | None = None,
    stop: Callable[[str], None] | None = None,
    held: bool | None = None,
) -> FastAPI:
    """The app on ``services``, else on services built from ``settings``
    with ``logbook`` behind the log page. ``settings_file`` is where the
    settings came from, for the log. ``stop`` ends the server, should a
    background loop end. ``held``: the lock of a running service on the
    database, taken already by the caller, False when another service
    marked the file, None when the app is to take it."""
    settings = settings or Settings()
    services = services or build_services(settings, logbook=logbook)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with serving(services, settings, settings_file, stop, held):
            yield

    app = FastAPI(
        title="mailbox-service",
        version=__version__,
        description=(
            "Unified REST API for several mail providers and accounts. "
            "Requests are limited per token, and without one per client "
            "address. Past the limit the API answers "
            "`429` with `Retry-After`."
        ),
        generate_unique_id_function=_operation_id,
        lifespan=lifespan,
        dependencies=[Depends(refuse_head)],
        # The documentation is a page of the UI's own at /ui/docs
        # (web/pages/routes/docs.py), which loads nothing from elsewhere,
        # and the document is at /v1/openapi.json with a token. The
        # framework's open pages and its open document are off.
        openapi_url=None,
        docs_url=None,
        swagger_ui_oauth2_redirect_url=None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.services = services

    web.install(app)
    return app


def _operation_id(route: APIRoute) -> str:
    """The function name, e.g. ``list_messages``.

    Stable and readable ids matter: client generators name methods after them,
    and the MCP server maps its tools onto them.
    """
    return route.name


def alert_rules() -> str:
    """The alerts on the figures of ``GET /v1/metrics``, for Prometheus.
    No key, no settings, nothing stored."""
    return exposition.alert_rules()


def openapi_json() -> str:
    """The OpenAPI document, formatted the way ``docs/mailbox-service/openapi.json``
    stores it. Built from the routes alone: no key, no OAuth app, nothing stored,
    and no look at the environment or a settings file, whose wrong value would
    end it."""
    settings = Settings.held({"storage": "memory", "sync_interval": 0})
    services = build_services(settings, oauth_clients={}, keys=EnvKeyProvider(None))
    app = create_app(settings, services)
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"
