"""The start of the pass-through program: no token of its own, so it
asks the service nothing at its start, and each caller is let in by the
token it brings. The way oauth starts the same way, with a way and a
protected resource of its own."""

from __future__ import annotations

import logging
import sys

import anyio

from ... import attach, serving
from ...callers import Protected, Way
from ...errors import MailboxError
from ...service import Environment, check, connector_as, from_environment
from ...settings import APP
from .settings import PassthroughSettings

# The source the log has always named, from before the programs.
logger = logging.getLogger("benethos_mailbox_mcp.cli")


def serve(settings: PassthroughSettings) -> None:
    """Starts the server whose callers each bring an API token, or a
    catalogue, or stops with the reason it may not serve as set."""
    if settings.catalogue:
        served(settings, catalogue(settings))
        return
    environment = service(settings)
    built = with_callers(settings, environment, Way())
    logger.info(
        "serving over %s for mailbox-service at %s, each caller with an "
        "API token of its own",
        settings.transport,
        environment.url,
    )
    served(settings, built)


def service(settings: PassthroughSettings) -> Environment:
    """The service as the settings name it, without a token: each caller
    brings its own. Without an address, the client's default."""
    return Environment(
        url=(settings.service_url or from_environment().url).rstrip("/"),
        token="",
        allow_http=settings.service_allow_http,
    )


def catalogue(settings: PassthroughSettings) -> serving.Server:
    """The server that lists the tools as the programs per caller list
    them and runs none but server_status, over HTTP alone. It asks no
    service and lets in no caller by a token. Of its settings it heeds
    those of serving alone: origins that name no host are still refused."""
    no_host = serving.hostless(settings.allowed_hosts, settings.allowed_origins)
    if no_host:
        sys.exit(f"{APP}: {no_host}")
    built = serving.build_catalogue(transport=settings.transport, per_caller=True)
    logger.warning(
        "catalogue: listing every tool over %s and running none but "
        "server_status, without a service",
        settings.transport,
    )
    return built


def unguarded(settings: PassthroughSettings) -> str | None:
    """Why the server may not serve as set, else None: origins that name
    no host, and the rule of ``serving.unguarded``, in which each
    caller's own token is the guard."""
    no_host = serving.hostless(settings.allowed_hosts, settings.allowed_origins)
    if no_host:
        return no_host
    return serving.unguarded(
        settings.host,
        None,
        settings.allowed_hosts,
        settings.allowed_origins,
        per_caller=True,
    )


def with_callers(
    settings: PassthroughSettings, environment: Environment, way: Way
) -> serving.Server:
    """The server whose callers each bring their own token, let in by
    ``way``. It asks the service nothing at its start: it has no token.
    An address of the service the client refuses stops the start, as in
    the token program."""
    refused = unguarded(settings)
    if refused:
        sys.exit(f"{APP}: {refused}")
    try:
        anyio.run(check, environment)
    except MailboxError as exc:
        sys.exit(f"{APP}: {exc}")
    fetches = attach.Fetches(
        settings.attach_fetches_at_once, settings.attach_fetches_per_caller
    )
    built = serving.build_passthrough(
        connector_as(environment),
        settings.rights_seconds,
        transport=settings.transport,
        way=way,
        fetches=fetches,
    )
    attach.started_per_caller(fetches)
    return built


def served(
    settings: PassthroughSettings,
    built: serving.Server,
    protected: Protected | None = None,
) -> None:
    """``built`` over streamable HTTP, behind the door of its callers,
    or as a catalogue without one."""
    serving.serve_http(
        built,
        host=settings.host,
        port=settings.port,
        path=settings.path,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
        log_level=settings.log_level,
        token=None,
        callers=serving.callers_of(built),
        protected=protected,
        catalogue=settings.catalogue,
    )
