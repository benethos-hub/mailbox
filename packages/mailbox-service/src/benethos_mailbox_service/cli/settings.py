"""``settings``: the settings the service reads while it runs, and those
the database rules once it is their source (docs/mailbox-service/concept/settings.md).

``settings list`` names the source, each setting, its value and where it
comes from. A secret says whether it is set, never its value or the
path of its file. ``settings import`` makes the database the source,
``settings use-file`` the configuration again, ``settings set`` and
``settings unset`` change one setting, ``settings app`` the app of a
provider in one step, its secret from a file or asked unseen, never an
argument. A running service takes a change within seconds. The host
needs no confirmation.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import SecretStr

from benethos_mailbox_common.settings import files

from ..config import Settings, load_settings, settings_file
from ..domain.activity import HOST
from ..domain.settings import (
    AT_START,
    SECRET_FILES,
    STEPS,
    TRIED_SAID,
    LiveSettings,
    Shown,
    applying,
    client_id_of,
    secret_of,
    setting_kind,
    tenant_of,
    variable,
)
from .common import Commands, UsageError, emit, say, stored

if TYPE_CHECKING:
    from ..assembly import Services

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
    _add_app(settings_commands, option)


def _add_app(commands: Commands, option: argparse.ArgumentParser) -> None:
    app = commands.add_parser(
        "app",
        help="change the app of a provider in one step: its client id, its "
        "secret and, for Microsoft, who may sign in. A setting not named "
        "stays, a new client id takes no secret of the app before",
        parents=[option],
    )
    app.add_argument("provider", choices=sorted(STEPS))
    app.add_argument("--client-id", help="the client id of the app")
    app.add_argument("--tenant", help="Microsoft: who may sign in")
    secret = app.add_mutually_exclusive_group()
    secret.add_argument(
        "--secret-file", type=Path, help="a file that holds the client secret"
    )
    secret.add_argument(
        "--secret-asked",
        action="store_true",
        help="ask for the client secret without showing it, or read it from stdin",
    )
    secret.add_argument(
        "--without-secret",
        action="store_true",
        help="an app of the operator without a secret, a public client",
    )
    secret.add_argument(
        "--remove",
        action="store_true",
        help="remove the app: Microsoft goes back to the project's app, Google "
        "has no sign-in",
    )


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
            _outside(done.outside)
        elif command == "use-file":
            _use_file(live)
        elif command == "set":
            name = _name(args.name)
            if name in SECRET_FILES:
                raise UsageError(
                    f"{name} is a secret, never an argument: set it with "
                    "settings app and --secret-file or --secret-asked"
                )
            live.set(name, _value(name, args.value), HOST)
            say(f"Changed {name}. {SOON}")
        elif command == "app":
            _app(services, args)
        else:
            name = _name(args.name)
            live.reset(name, HOST)
            say(f"Set {name} back to its default. {SOON}")


def _app(services: Services, args: argparse.Namespace) -> None:
    """The app of a provider. A new secret is tried first on a connected
    account of the provider: one it refuses is not written."""
    import anyio

    step = args.provider
    if args.remove:
        if args.client_id is not None or args.tenant is not None:
            raise UsageError("--remove takes no other setting of the app")
        services.settings.live.reset_app(step, HOST)
        say(f"Removed the app {step}. {SOON}")
        return
    changes: dict[str, Any] = {}
    if args.client_id is not None:
        changes[client_id_of(step)] = args.client_id
    if args.tenant is not None:
        tenant = tenant_of(step)
        if tenant is None:
            raise UsageError(f"the app {step} has no tenant")
        changes[tenant] = args.tenant
    secret = secret_of(step)
    if args.secret_file is not None:
        changes[secret] = _in_file(args.secret_file)
    elif args.secret_asked:
        changes[secret] = _asked()
    elif args.without_secret:
        changes[secret] = None
    if not changes:
        raise UsageError("name a setting of the app, or --remove")
    tried = anyio.run(services.settings.tried, step, changes)
    services.settings.live.set_app(step, changes, HOST)
    say(f"Changed the app {step}.{TRIED_SAID[tried]} {SOON}")


def _in_file(path: Path) -> SecretStr:
    """The client secret ``path`` holds. An empty one would remove the
    stored secret, which ``--without-secret`` alone asks for."""
    text = files.secret_file(path)
    if not text:
        raise UsageError(f"{path} holds no client secret")
    return SecretStr(text)


def _asked() -> SecretStr:
    """A client secret from the terminal, unseen, or from stdin."""
    text = (
        getpass.getpass("Client secret: ")
        if sys.stdin.isatty()
        else sys.stdin.readline()
    ).strip()
    if not text:
        raise UsageError("no client secret given")
    return SecretStr(text)


def _outside(places: tuple[str, ...]) -> None:
    for place in places:
        say(f"A secret taken is still held by {place}: remove it there.")


def _list(live: LiveSettings, named: Path | None) -> None:
    shown = applying(live)
    if shown.source == "database":
        emit("The changeable settings come from the database.")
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
            if setting.unread:
                line += ", the database holds a value this version cannot read"
            if setting.configured is not None:
                line += f", the configuration names {_shown(setting.configured)}"
            emit(line)
    emit("")
    emit(f"{len(AT_START)} settings are read at the start alone, not listed here.")


def _use_file(live: LiveSettings) -> None:
    done = live.use_file(HOST)
    for name in done.unread:
        say(
            f"{variable(name)} is stored in a form this version cannot read "
            "and has no line: the value of the configuration applies."
        )
    if not done.lines:
        stays = "" if done.unread else " Every value stays."
        say(f"The configuration is the source again.{stays} {SOON}")
        return
    say(
        "The configuration is the source again. To keep the values that "
        f"applied, put these lines into the settings file. {SOON}"
    )
    for line in done.lines:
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
