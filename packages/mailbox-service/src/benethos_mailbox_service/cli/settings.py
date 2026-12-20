"""``settings list``: the settings the service reads while it runs, each
with its value and where it comes from. A secret says whether it is
set, never its value or the path of its file."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from ..config import load_settings, settings_file
from ..domain.system import AT_START, SECRET_FILES, Shown, applying, variable
from .common import Commands, emit


def add(commands: Commands, option: argparse.ArgumentParser) -> None:
    settings = commands.add_parser(
        "settings", help="the settings the service runs with", parents=[option]
    )
    settings_commands = settings.add_subparsers(dest="settings_command", required=True)
    settings_commands.add_parser(
        "list",
        help="each setting read while the service runs, its value and where "
        "it comes from. A secret shows only whether it is set",
        parents=[option],
    )


def run(args: argparse.Namespace) -> None:
    settings = load_settings(args.env_file)
    named = settings_file(args.env_file)
    environment = {name.upper() for name in os.environ}
    for index, group in enumerate(applying(settings)):
        if index:
            emit("")
        emit(group.title)
        width = max(len(shown.variable) for shown in group.settings)
        for shown in group.settings:
            origin = _origin(shown, environment, named)
            emit(f"  {shown.variable:<{width}}  {_written(shown)}  ({origin})")
    emit("")
    emit(f"{len(AT_START)} settings are read at the start alone, not listed here.")


def _written(shown: Shown) -> str:
    if shown.kind == "secret":
        return "set" if shown.set else "not set"
    value = shown.value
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
    names = [shown.name]
    if shown.name in SECRET_FILES:
        names.append(SECRET_FILES[shown.name])
    if any(variable(name) in environment for name in names):
        return "environment"
    return f"settings file {named}" if named is not None else "environment"
