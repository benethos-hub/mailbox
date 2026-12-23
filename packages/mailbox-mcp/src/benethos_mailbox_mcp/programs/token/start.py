"""The start of the token program: the service as the settings name it,
the checks of how the server may serve, then the server with the tools
the token may use, or a catalogue, over stdio or streamable HTTP."""

from __future__ import annotations

import logging
import sys

from ... import attach, serving
from ...errors import MailboxError, ToolError
from ...service import Environment, connector, environment_of
from ...settings import APP
from .settings import TokenSettings

logger = logging.getLogger(__name__)


def serve(settings: TokenSettings) -> None:
    """Starts the server of the token program, or stops with the reason
    it may not serve as set."""
    bearer = settings.bearer_token
    token = bearer.get_secret_value() if bearer else None
    refused = unguarded(settings, token)
    if refused:
        sys.exit(f"{APP}: {refused}")
    if settings.catalogue:
        built = catalogue(settings)
    else:
        service = settings.service_token
        mine = service.get_secret_value() if service else ""
        built = with_tools(settings, environment_of(settings, mine))
    if settings.transport == "stdio":
        serving.serve_stdio(built, token)
        return
    serving.serve_http(built, settings, token=token)


def unguarded(settings: TokenSettings, bearer: str | None) -> str | None:
    """Why the server may not serve as set, else None: the rule of
    ``serving.refusal``, asked before the service is. Over stdio nothing
    reaches it but its client."""
    if settings.transport == "stdio":
        return None
    return serving.refusal(settings, bearer, per_caller=False)


def catalogue(settings: TokenSettings) -> serving.Server:
    """The server that only lists its tools. It asks no service and never
    sends a service token, which may stand beside it."""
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
            as_file_bytes=settings.as_file_bytes,
        )
    except (MailboxError, ToolError) as exc:
        sys.exit(f"{APP}: {exc}")
    attach.started(allowed)
    return built
