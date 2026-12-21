"""What the command line starts: the service as the settings name it,
the checks of how the server may serve, and the server of each way, a
catalogue, the fixed way or the per-caller ways."""

from __future__ import annotations

import logging
import sys

import anyio

from .. import attach, serving
from ..callers import Protected, Way
from ..errors import MailboxError, ToolError
from ..service import Environment, check, connector, connector_as, from_environment
from ..settings import config

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.cli")


def service(settings: config.Settings) -> Environment:
    """The service as the settings name it. Without an address, the
    client's default."""
    token = settings.service_token
    return Environment(
        url=(settings.service_url or from_environment().url).rstrip("/"),
        token=token.get_secret_value() if token else "",
        allow_http=settings.service_allow_http,
    )


def unguarded(settings: config.Settings, bearer: str | None) -> str | None:
    """Why the server may not serve as set, else None: the rule of
    ``serving.unguarded``, asked before the service is, and in
    pass-through those of ``_passthrough_refused`` first. A catalogue
    serves no working tool. Origins that name no host are refused over
    HTTP in every case."""
    if settings.transport != "stdio":
        no_host = serving.hostless(settings.allowed_hosts, settings.allowed_origins)
        if no_host:
            return no_host
    if settings.catalogue:
        return None
    per_caller = settings.callers in config.PER_CALLER
    refused = _passthrough_refused(settings) if per_caller else _oauth_unused(settings)
    if refused:
        return refused
    if settings.transport == "stdio":
        return None
    return serving.unguarded(
        settings.host,
        bearer,
        settings.allowed_hosts,
        settings.allowed_origins,
        per_caller=per_caller,
    )


def _oauth_unused(settings: config.Settings) -> str | None:
    """Why the settings of the way oauth are refused in another way: set,
    they would do nothing, and nobody should believe they do."""
    name = config.variable
    if settings.public_url is not None or settings.authorization_server is not None:
        return (
            f"{name('public_url')} and {name('authorization_server')} are for "
            f"{name('callers')}=oauth alone: unset them, or set that way"
        )
    return None


def _passthrough_refused(settings: config.Settings) -> str | None:
    """Why the callers may not bring their own tokens as set, else None.
    Each reason names the settings, never a value."""
    name = config.variable
    way = f"{name('callers')}={settings.callers}"
    if settings.transport == "stdio":
        return (
            f"{way} needs {name('transport')}=streamable-http: over stdio "
            "no caller brings a token"
        )
    if settings.service_token is not None:
        return (
            f"{way} takes no {name('service_token')} or "
            f"{name('service_token_file')}: each caller brings its own token, "
            "and the server keeps none to fall back on"
        )
    if settings.bearer_token is not None:
        return (
            f"{way} takes no {name('bearer_token')} or "
            f"{name('bearer_token_file')}: each caller's own token is the guard"
        )
    if settings.rights_seconds == 0:
        return (
            f"{way} needs {name('rights_seconds')} above 0: a caller's rights "
            "are asked for again after it"
        )
    if settings.attach_dirs or settings.attach_urls:
        return (
            f"{way} attaches no file from a folder or an address: unset "
            f"{name('attach_dirs')} and {name('attach_urls')}"
        )
    if settings.callers == "oauth":
        if settings.public_url is None or settings.authorization_server is None:
            return (
                f"{way} needs {name('public_url')}, the address clients reach "
                f"this server at, and {name('authorization_server')}, the "
                "address of the authorization server"
            )
    elif settings.public_url is not None or settings.authorization_server is not None:
        return _oauth_unused(settings)
    return None


def catalogue(settings: config.Settings, environment: Environment) -> serving.Server:
    """The server that only lists its tools. A token beside it is refused:
    a server meant to act would serve no working tool."""
    if environment.token:
        catalogue = config.variable("catalogue")
        sys.exit(
            f"{config.APP}: {catalogue} lists the tools without a service. "
            f"Unset {config.variable('service_token')}, or unset {catalogue} "
            "to use the tools."
        )
    built = serving.build_catalogue(transport=settings.transport)
    logger.warning(
        "catalogue: listing every tool over %s and running none but "
        "server_status, without a service",
        settings.transport,
    )
    return built


def built(settings: config.Settings, environment: Environment) -> serving.Server:
    """The server with the tools the token may use, asked at the
    service, and where its tools may attach files from."""
    allowed = attach.Allowed(tuple(settings.attach_dirs), settings.attach_addresses)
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
        sys.exit(f"{config.APP}: {exc}")
    attach.started(allowed)
    return built


def passthrough(settings: config.Settings, environment: Environment) -> serving.Server:
    """The server whose callers each bring their own token. It asks the
    service nothing at its start: it has no token. An address of the
    service the client refuses stops the start, as in the fixed way."""
    try:
        anyio.run(check, environment)
    except MailboxError as exc:
        sys.exit(f"{config.APP}: {exc}")
    way = Way(settings.public_url if settings.callers == "oauth" else None)
    built = serving.build_passthrough(
        connector_as(environment),
        settings.rights_seconds,
        transport=settings.transport,
        way=way,
    )
    if way.resource is None:
        logger.info(
            "serving over %s for mailbox-service at %s, each caller with an "
            "API token of its own",
            settings.transport,
            environment.url,
        )
    else:
        logger.info(
            "serving over %s for mailbox-service at %s in the way oauth, as "
            "%s, each caller with the token of a connected app from %s",
            settings.transport,
            environment.url,
            way.resource,
            settings.authorization_server,
        )
    return built


def protected(settings: config.Settings) -> Protected | None:
    """The protected resource of the way oauth, else None."""
    if settings.catalogue or settings.callers != "oauth":
        return None
    if settings.public_url is None or settings.authorization_server is None:
        return None
    return Protected(settings.public_url, settings.authorization_server)
