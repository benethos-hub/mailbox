"""The command line of the MCP server: its options over the settings
(``config``), the log, and the start over stdio or streamable HTTP, or
as a catalogue. ``--list-tools`` prints the tools and starts nothing.
The tools and what the token may do are ``server``'s."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import get_args

import anyio
from pydantic import ValidationError

from benethos_mailbox_common.log import lines, redact
from benethos_mailbox_common.settings import files

from . import __version__, callers, config, server, sources, transport
from .client import Environment, check, connector, connector_as, from_environment
from .errors import MailboxError, ToolError
from .protected import Protected

logger = logging.getLogger(__name__)


TRANSPORTS = get_args(config.Transport)
LOG_LEVELS = get_args(config.LogLevel)
# Loggers held at WARNING whatever the level. httpx names every request
# with its URL at INFO, and a URL carries search terms and message ids.
# The client asks the service through httpx, the MCP library brings
# httpx2, its own copy under new names. The MCP library names each
# request. The client keeps this log in its files.
HELD_AT_WARNING = ("httpx", "httpcore", "httpx2", "httpcore2", "mcp")


def _build_parser() -> argparse.ArgumentParser:
    """Options on the command line win over ``MAILBOX_MCP_*`` in the
    environment, which win over the settings file, which wins over the
    defaults of ``config.Settings``. The bearer token has no option: an
    argument shows in the process list."""
    parser = argparse.ArgumentParser(prog=config.APP)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="print every tool as a client lists it, as JSON, and exit. "
        "Needs no service and no token.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        metavar="PATH",
        help=f"the settings file, else {config.ENV_FILE_VARIABLE}, else "
        f"{config.ENV_FILE} if it exists, else .env in the config folder of "
        "the operating system. The environment wins over it.",
    )
    # No defaults here: an option not given leaves its setting to the
    # environment, the file and config.Settings.
    parser.add_argument("--transport", choices=TRANSPORTS)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--path")
    parser.add_argument(
        "--allowed-hosts",
        help="comma-separated Host values, e.g. mcp.example.org:443",
    )
    parser.add_argument("--allowed-origins", help="comma-separated Origin values")
    parser.add_argument("--log-level", type=str.upper, choices=LOG_LEVELS)
    parser.add_argument(
        "--attach-dir",
        action="extend",
        nargs="*",
        metavar="FOLDER",
        help="a folder a tool may attach a file from by its path, several "
        "after one option or the option again. Given, it takes the place of "
        f"{config.variable('attach_dirs')}.",
    )
    return parser


def _settings(
    parser: argparse.ArgumentParser, args: argparse.Namespace, found: Path | None
) -> config.Settings:
    """The settings, the options first. A wrong value is refused as
    argparse refuses an option, with the setting's name. A token's value
    is never shown."""
    try:
        return config.load_settings(
            found,
            transport=args.transport,
            host=args.host,
            port=args.port,
            path=args.path,
            allowed_hosts=args.allowed_hosts,
            allowed_origins=args.allowed_origins,
            log_level=args.log_level,
            # Given without a folder, as an empty field of the extension
            # leaves it, or with empty ones alone: not given.
            attach_dirs=[d for d in args.attach_dir or () if d.strip()] or None,
        )
    except ValidationError as exc:
        # Each setting and its rule, never what was given.
        parser.error("; ".join(files.problems(config.Settings, exc)))


def _service(settings: config.Settings) -> Environment:
    """The service as the settings name it. Without an address, the
    client's default."""
    token = settings.service_token
    return Environment(
        url=(settings.service_url or from_environment().url).rstrip("/"),
        token=token.get_secret_value() if token else "",
        allow_http=settings.service_allow_http,
    )


def _unguarded(settings: config.Settings, bearer: str | None) -> str | None:
    """Why the server may not serve as set, else None: the rule of
    ``transport.unguarded``, asked before the service is, and in
    pass-through those of ``_passthrough_refused`` first. A catalogue
    serves no working tool. Origins that name no host are refused over
    HTTP in every case."""
    if settings.transport != "stdio":
        no_host = transport.hostless(settings.allowed_hosts, settings.allowed_origins)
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
    return transport.unguarded(
        settings.host,
        bearer,
        settings.allowed_hosts,
        settings.allowed_origins,
        passthrough=per_caller,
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


def configure_logging(level: str) -> None:
    """The lines of the service's log (``benethos_mailbox_common.log.lines``):
    short and in colour on a terminal, else plain, a noted secret masked.
    The server's own lines at ``level``, those of a library from WARNING
    on."""
    # stderr only: on stdio, stdout carries the JSON-RPC stream.
    lines.to_stream(__name__.rpartition(".")[0], level)
    for name in HELD_AT_WARNING:
        logging.getLogger(name).setLevel(logging.WARNING)


def _catalogue(settings: config.Settings, environment: Environment) -> server.Server:
    """The server that only lists its tools. A token beside it is refused:
    a server meant to act would serve no working tool."""
    if environment.token:
        catalogue = config.variable("catalogue")
        sys.exit(
            f"{config.APP}: {catalogue} lists the tools without a service. "
            f"Unset {config.variable('service_token')}, or unset {catalogue} "
            "to use the tools."
        )
    built = server.build_catalogue(transport=settings.transport)
    logger.warning(
        "catalogue: listing every tool over %s and running none but "
        "server_status, without a service",
        settings.transport,
    )
    return built


def _built(settings: config.Settings, environment: Environment) -> server.Server:
    """The server with the tools the token may use, asked at the
    service, and where its tools may attach files from."""
    allowed = sources.Allowed(tuple(settings.attach_dirs), settings.attach_addresses)
    try:
        built = server.start(
            connector(environment),
            settings.rights_seconds,
            transport=settings.transport,
            url=environment.url,
            token_set=bool(environment.token),
            allowed=allowed,
        )
    except (MailboxError, ToolError) as exc:
        sys.exit(f"{config.APP}: {exc}")
    sources.started(allowed)
    return built


def _passthrough(settings: config.Settings, environment: Environment) -> server.Server:
    """The server whose callers each bring their own token. It asks the
    service nothing at its start: it has no token. An address of the
    service the client refuses stops the start, as in the fixed way."""
    try:
        anyio.run(check, environment)
    except MailboxError as exc:
        sys.exit(f"{config.APP}: {exc}")
    way = callers.Way(settings.public_url if settings.callers == "oauth" else None)
    built = server.build_passthrough(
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


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.list_tools:
        sys.stdout.write(anyio.run(server.tools_json))
        return
    try:
        found = config.settings_file(args.env_file)
    except FileNotFoundError as exc:
        sys.exit(f"{config.APP}: {exc}")
    settings = _settings(parser, args, found)
    configure_logging(settings.log_level)
    if found is not None:
        logger.info("Settings from %s", found)
    environment = _service(settings)
    bearer = settings.bearer_token
    token = bearer.get_secret_value() if bearer else None
    refused = _unguarded(settings, token)
    if refused:
        sys.exit(f"{config.APP}: {refused}")
    # No line names either token. Noted, a slip still writes ***.
    for secret in (environment.token, token):
        if secret:
            redact.note(secret)
    if settings.catalogue:
        built = _catalogue(settings, environment)
    elif settings.callers in config.PER_CALLER:
        built = _passthrough(settings, environment)
    else:
        built = _built(settings, environment)
    if settings.transport == "stdio":
        transport.serve_stdio(built, token)
        return
    transport.serve_http(
        built,
        host=settings.host,
        port=settings.port,
        path=settings.path,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
        log_level=settings.log_level,
        token=token,
        catalogue=settings.catalogue,
        callers=server.callers_of(built),
        protected=_protected(settings),
    )


def _protected(settings: config.Settings) -> Protected | None:
    """The protected resource of the way oauth, else None."""
    if settings.catalogue or settings.callers != "oauth":
        return None
    if settings.public_url is None or settings.authorization_server is None:
        return None
    return Protected(settings.public_url, settings.authorization_server)
