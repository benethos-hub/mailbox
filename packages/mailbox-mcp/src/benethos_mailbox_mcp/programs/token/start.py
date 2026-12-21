"""The start of the token program: the service as the settings name it,
the checks of how the server may serve, then the server with the tools
the token may use, or a catalogue, over stdio or streamable HTTP."""

from __future__ import annotations

import logging
import sys

from ... import attach, serving
from ...errors import MailboxError, ToolError
from ...service import Environment, connector, from_environment
from ...settings import APP, variable
from .settings import TokenSettings

# The source the log has always named, from before the programs.
logger = logging.getLogger("benethos_mailbox_mcp.cli")


def serve(settings: TokenSettings) -> None:
    """Starts the server of the token program, or stops with the reason
    it may not serve as set."""
    bearer = settings.bearer_token
    token = bearer.get_secret_value() if bearer else None
    environment = service(settings)
    refused = unguarded(settings, token)
    if refused:
        sys.exit(f"{APP}: {refused}")
    if settings.catalogue:
        built = catalogue(settings, environment)
    else:
        built = with_tools(settings, environment)
    if settings.transport == "stdio":
        serving.serve_stdio(built, token)
        return
    serving.serve_http(
        built,
        host=settings.host,
        port=settings.port,
        path=settings.path,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
        log_level=settings.log_level,
        token=token,
        catalogue=settings.catalogue,
    )


def service(settings: TokenSettings) -> Environment:
    """The service as the settings name it. Without an address, the
    client's default."""
    token = settings.service_token
    return Environment(
        url=(settings.service_url or from_environment().url).rstrip("/"),
        token=token.get_secret_value() if token else "",
        allow_http=settings.service_allow_http,
    )


def unguarded(settings: TokenSettings, bearer: str | None) -> str | None:
    """Why the server may not serve as set, else None: the rule of
    ``serving.unguarded``, asked before the service is. A catalogue
    serves no working tool. Origins that name no host are refused over
    HTTP in every case."""
    if settings.transport == "stdio":
        return None
    no_host = serving.hostless(settings.allowed_hosts, settings.allowed_origins)
    if no_host:
        return no_host
    if settings.catalogue:
        return None
    return serving.unguarded(
        settings.host, bearer, settings.allowed_hosts, settings.allowed_origins
    )


def catalogue(settings: TokenSettings, environment: Environment) -> serving.Server:
    """The server that only lists its tools. A token beside it is refused:
    a server meant to act would serve no working tool."""
    if environment.token:
        catalogue = variable("catalogue")
        sys.exit(
            f"{APP}: {catalogue} lists the tools without a service. "
            f"Unset {variable('service_token')}, or unset {catalogue} "
            "to use the tools."
        )
    built = serving.build_catalogue(transport=settings.transport)
    logger.warning(
        "catalogue: listing every tool over %s and running none but "
        "server_status, without a service",
        settings.transport,
    )
    return built


def with_tools(settings: TokenSettings, environment: Environment) -> serving.Server:
    """The server with the tools the token may use, asked at the
    service, and where its tools may attach files from."""
    allowed = attach.Allowed(
        tuple(settings.attach_dirs),
        settings.attach_addresses,
        fetches=attach.Fetches(settings.attach_fetches_at_once),
    )
    try:
        built = serving.start(
            connector(environment),
            settings.rights_seconds,
            transport=settings.transport,
            url=environment.url,
            token_set=bool(environment.token),
            allowed=allowed,
        )
    except (MailboxError, ToolError) as exc:
        sys.exit(f"{APP}: {exc}")
    attach.started(allowed)
    return built
