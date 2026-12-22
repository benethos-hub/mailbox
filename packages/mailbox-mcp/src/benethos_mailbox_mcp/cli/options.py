"""The programs of the command and their options: a sub-command per
program, the token program without one. Options on the command line win
over ``MAILBOX_MCP_*`` in the environment, which win over the settings
file, which wins over the defaults of the program's settings. A token
has no option: an argument shows in the process list."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_args

from .. import __version__, programs
from ..settings import APP, Base, LogLevel, Transport, config, variable

TRANSPORTS = get_args(Transport)
LOG_LEVELS = get_args(LogLevel)
# The program without a sub-command.
DEFAULT = "token"


@dataclass(frozen=True, slots=True)
class Program:
    """A program of the command: its settings, its start, and whether
    each caller brings a token of its own."""

    settings: type[Base]
    serve: Callable[[Any], None]
    summary: str
    per_caller: bool = False


PROGRAMS = {
    "token": Program(
        programs.token.TokenSettings,
        programs.token.serve,
        "the server with its one token, MAILBOX_SERVICE_TOKEN",
    ),
    "passthrough": Program(
        programs.passthrough.PassthroughSettings,
        programs.passthrough.serve,
        "each caller with an API token of its own, over HTTP",
        per_caller=True,
    ),
    "oauth": Program(
        programs.oauth.OAuthSettings,
        programs.oauth.serve,
        "each caller with the token of a connected app, over HTTP",
        per_caller=True,
    ),
}


def split(argv: list[str]) -> tuple[str, list[str]]:
    """The program the arguments name first, and the rest. Without one
    the token program, so the command of an installation before the
    programs starts as it did."""
    if argv and argv[0] in PROGRAMS:
        return argv[0], argv[1:]
    return DEFAULT, argv


def parser(program: str) -> argparse.ArgumentParser:
    """The options of ``program``, and of the command itself without a
    sub-command."""
    named = program != DEFAULT
    found = argparse.ArgumentParser(
        prog=f"{APP} {program}" if named else APP,
        description=None if named else _programs(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    found.add_argument("--version", action="version", version=__version__)
    found.add_argument(
        "--list-tools",
        action="store_true",
        help="print every tool as a client of this program lists it, as JSON, "
        "and exit. Needs no service and no token.",
    )
    found.add_argument(
        "--env-file",
        type=Path,
        metavar="PATH",
        help=f"the settings file, else {config.ENV_FILE_VARIABLE}, else "
        f"{config.ENV_FILE} if it exists, else .env in the config folder of "
        "the operating system. The environment wins over it.",
    )
    # No defaults here: an option not given leaves its setting to the
    # environment, the file and the program's settings.
    if not PROGRAMS[program].per_caller:
        found.add_argument("--transport", choices=TRANSPORTS)
    found.add_argument("--host")
    found.add_argument("--port", type=int)
    found.add_argument("--path")
    found.add_argument(
        "--allowed-hosts",
        help="comma-separated Host values as clients send them, e.g. "
        "mcp.example.org, with a port only where it is not the scheme's own, "
        "as in 127.0.0.1:8000",
    )
    found.add_argument("--allowed-origins", help="comma-separated Origin values")
    found.add_argument("--log-level", type=str.upper, choices=LOG_LEVELS)
    if not PROGRAMS[program].per_caller:
        found.add_argument(
            "--attach-dir",
            action="extend",
            nargs="*",
            metavar="FOLDER",
            help="a folder a tool may attach a file from by its path, several "
            "after one option or the option again. Given, it takes the place "
            f"of {variable('attach_dirs')}.",
        )
    return found


def given(program: str, args: argparse.Namespace) -> dict[str, object]:
    """The settings the options of ``program`` name, None where one was
    not given."""
    found: dict[str, object] = {
        "host": args.host,
        "port": args.port,
        "path": args.path,
        "allowed_hosts": args.allowed_hosts,
        "allowed_origins": args.allowed_origins,
        "log_level": args.log_level,
    }
    if not PROGRAMS[program].per_caller:
        found["transport"] = args.transport
        # Given without a folder, as an empty field of the extension
        # leaves it, or with empty ones alone: not given.
        found["attach_dirs"] = [d for d in args.attach_dir or () if d.strip()] or None
    return found


def _programs() -> str:
    """The programs, for the help of the command."""
    lines = [f"  {name:<12} {each.summary}" for name, each in PROGRAMS.items()]
    return (
        f"The MCP server of benethos-mailbox-service, as one of three programs,\n"
        f"named first. Without one it is the {DEFAULT} program:\n\n"
        + "\n".join(lines)
        + f"\n\n{APP} PROGRAM --help names the options of each."
    )
