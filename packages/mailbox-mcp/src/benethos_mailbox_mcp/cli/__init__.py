"""The command line of the MCP server: its options over the settings
(``settings``), the log (``log``), and the start over stdio or
streamable HTTP, or as a catalogue (``start``). ``--list-tools`` prints
the tools and starts nothing. The tools and what the token may do are
``serving``'s."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import get_args

import anyio
from pydantic import ValidationError

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.settings import files

from .. import __version__, serving
from ..settings import config
from . import log, start

logger = logging.getLogger(__name__)


TRANSPORTS = get_args(config.Transport)
LOG_LEVELS = get_args(config.LogLevel)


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
        settings = config.load_settings(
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
    return settings


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.list_tools:
        sys.stdout.write(anyio.run(serving.tools_json))
        return
    try:
        found = config.settings_file(args.env_file)
    except FileNotFoundError as exc:
        sys.exit(f"{config.APP}: {exc}")
    settings = _settings(parser, args, found)
    log.configure_logging(settings.log_level)
    if found is not None:
        logger.info("Settings from %s", found)
    environment = start.service(settings)
    bearer = settings.bearer_token
    token = bearer.get_secret_value() if bearer else None
    refused = start.unguarded(settings, token)
    if refused:
        sys.exit(f"{config.APP}: {refused}")
    # No line names either token. Noted, a slip still writes ***.
    for secret in (environment.token, token):
        if secret:
            redact.note(secret)
    if settings.catalogue:
        built = start.catalogue(settings, environment)
    elif settings.callers in config.PER_CALLER:
        built = start.passthrough(settings, environment)
    else:
        built = start.built(settings, environment)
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
        callers=serving.callers_of(built),
        protected=start.protected(settings),
    )


__all__ = ["main"]
