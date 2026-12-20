"""``settings``: the settings the service reads while it runs, and those
the database rules once it is their source (docs/mailbox-service/concept/settings.md).

``settings list`` names the source, each setting, its value and where it
comes from. A secret says whether it is set, never its value or the
path of its file. ``settings import`` makes the database the source,
``settings use-file`` the configuration again, ``settings set`` and
``settings unset`` change one setting. A running service takes a change
within seconds. The host needs no confirmation.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from ..config import Settings, load_settings, settings_file
from ..domain.activity import HOST
from ..domain.system import (
    AT_START,
    SECRET_FILES,
    LiveSettings,
    Shown,
    applying,
    setting_kind,
    variable,
)
from .common import Commands, UsageError, emit, say, stored

# What a change says of a running service.
SOON = "A running service takes it within seconds."


def add(commands: Commands, option: argparse.ArgumentParser) -> None:
    settings = commands.add_parser(
        "settings", help="the settings the service runs with", parents=[option]
    )
    settings_commands = settings.add_subparsers(dest="settings_command", required=True)
    settings_commands.add_parser(
        "list",
        help="where the settings come from, each setting read while the "
        "service runs, its value and where it comes from. A secret shows "
        "only whether it is set",
        parents=[option],
    )
    taking = settings_commands.add_parser(
        "import",
        help="make the database the source of the settings that change while "
        "the service runs, with the values the configuration names",
        parents=[option],
    )
    taking.add_argument(
        "--overwrite",
        action="store_true",
        help="take the value of the configuration also where the database "
        "holds another one",
    )
    settings_commands.add_parser(
        "use-file",
        help="make the configuration the source again, and print the lines a "
        "settings file needs to keep the values that apply",
        parents=[option],
    )
    setting = settings_commands.add_parser(
        "set",
        help="change one setting the database rules. A list is written as "
        "JSON, as the environment takes it",
        parents=[option],
    )
    setting.add_argument("name")
    setting.add_argument("value")
    unset = settings_commands.add_parser(
        "unset", help="set one setting back to its default", parents=[option]
    )
    unset.add_argument("name")


def run(args: argparse.Namespace) -> None:
    from ..assembly import opened

    settings = load_settings(args.env_file)
    command = args.settings_command
    if command != "list":
        stored(settings, "changes of the settings")
    with opened(settings) as services:
        live = services.settings.live
        if command == "list":
            if settings.storage == "memory":
                # Kept nowhere: what a service with these settings would
                # take at its start.
                live.take_once()
            _list(live, settings_file(args.env_file))
        elif command == "import":
            done = live.import_settings(HOST, overwrite=args.overwrite)
            taken = ", ".join(done.taken) or "no value"
            say(
                f"The database is the source of the settings now. Took {taken} "
                f"from the configuration. {SOON}"
            )
        elif command == "use-file":
            _use_file(live)
        elif command == "set":
            name = _name(args.name)
            live.set(name, _value(name, args.value), HOST)
            say(f"Changed {name}. {SOON}")
        else:
            name = _name(args.name)
            live.reset(name, HOST)
            say(f"Set {name} back to its default. {SOON}")


def _list(live: LiveSettings, named: Path | None) -> None:
    shown = applying(live)
    if shown.source == "database":
        emit("The settings of connected apps come from the database.")
    else:
        emit("The settings come from the environment and the settings file.")
    environment = {name.upper() for name in os.environ}
    for group in shown.groups:
        emit("")
        emit(group.title)
        width = max(len(setting.variable) for setting in group.settings)
        for setting in group.settings:
            origin = _origin(setting, environment, named)
            line = f"  {setting.variable:<{width}}  {_written(setting)}  ({origin})"
            if setting.changeable:
                line += " changeable"
            if setting.configured is not None:
                line += f", the configuration names {_shown(setting.configured)}"
            emit(line)
    emit("")
    emit(f"{len(AT_START)} settings are read at the start alone, not listed here.")


def _use_file(live: LiveSettings) -> None:
    lines = live.use_file(HOST)
    if not lines:
        say(f"The configuration is the source again. Every value stays. {SOON}")
        return
    say(
        "The configuration is the source again. To keep the values that "
        f"applied, put these lines into the settings file. {SOON}"
    )
    for line in lines:
        emit(line)


def _name(given: str) -> str:
    """A setting by its name, or by the variable of the environment."""
    prefix = variable("")
    name = given[len(prefix) :] if given.upper().startswith(prefix) else given
    return name.lower()


def _value(name: str, given: str) -> Any:
    field = Settings.model_fields.get(name)
    if field is None or setting_kind(field.annotation) != "list":
        return given
    try:
        return json.loads(given)
    except ValueError:
        raise UsageError(f"{name} is a list, written as JSON") from None


def _written(shown: Shown) -> str:
    if shown.kind == "secret":
        return "set" if shown.set else "not set"
    return _shown(shown.value)


def _shown(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return json.dumps(value)
    return str(value)


def _origin(shown: Shown, environment: set[str], named: Path | None) -> str:
    if shown.origin == "default":
        return "default"
    if shown.origin == "changed":
        return "changed"
    if shown.changeable:
        return "taken from the configuration"
    names = [shown.name]
    if shown.name in SECRET_FILES:
        names.append(SECRET_FILES[shown.name])
    if any(variable(name) in environment for name in names):
        return "environment"
    return f"settings file {named}" if named is not None else "environment"
