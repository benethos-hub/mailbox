"""The command line of the MCP server: the program, named first, its
options over its settings (``options``), the settings it does not take
(``others``), and the log (``log``). Then the program starts itself.
``--list-tools`` prints the tools as the program lists them and starts
nothing. The tools and what
a token may do are ``serving``'s."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import anyio
from pydantic import SecretStr, ValidationError

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.settings import files

from .. import serving
from ..settings import APP, Base, load_settings, seen, settings_file
from . import log, options, others

logger = logging.getLogger(__name__)


def _settings(
    parser: argparse.ArgumentParser,
    program: str,
    args: argparse.Namespace,
    found: Path | None,
) -> Base:
    """The settings of ``program``, the options first. A wrong value is
    refused as argparse refuses an option, with the setting's name. A
    token's value is never shown."""
    kind = options.PROGRAMS[program].settings
    try:
        settings = load_settings(kind, found, **options.given(program, args))
    except ValidationError as exc:
        # Each setting and its rule, never what was given.
        parser.error("; ".join(files.problems(kind, exc)))
    return settings


def _fields() -> dict[str, set[str]]:
    """The settings of each program, by their fields."""
    return {
        name: set(each.settings.model_fields) for name, each in options.PROGRAMS.items()
    }


def main(argv: list[str] | None = None) -> None:
    program, rest = options.split(sys.argv[1:] if argv is None else argv)
    parser = options.parser(program)
    args = parser.parse_args(rest)
    if getattr(args, "list_tools", False):
        per_caller = options.PROGRAMS[program].per_caller
        sys.stdout.write(anyio.run(serving.tools_json, per_caller))
        return
    try:
        found = settings_file(args.env_file)
    except FileNotFoundError as exc:
        sys.exit(f"{APP}: {exc}")
    fields = _fields()
    try:
        look = seen(set().union(*fields.values()) - fields[program], found)
    except ValueError as exc:
        # A settings file that is not UTF-8. Nothing is checked here yet.
        sys.exit(f"{APP}: {exc}")
    refused = others.callers_refused(program, look.callers)
    if refused:
        sys.exit(f"{APP}: {refused}")
    settings = _settings(parser, program, args, found)
    log.configure_logging(settings.log_level)
    if found is not None:
        logger.info("Settings from %s", found)
    if look.callers is not None:
        others.callers_noted()
    refused = others.foreign_refused(program, look.names, fields)
    if refused:
        sys.exit(f"{APP}: {refused}")
    # No line names a token. Noted, a slip still writes ***.
    for value in settings.__dict__.values():
        if isinstance(value, SecretStr) and value.get_secret_value():
            redact.note(value.get_secret_value())
    options.PROGRAMS[program].serve(settings)


__all__ = ["main"]
