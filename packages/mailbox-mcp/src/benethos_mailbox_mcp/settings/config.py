"""Where the settings file of the MCP server is, the names of its
settings, and how a program reads its settings: the command line, else
the environment, else the optional settings file, else the defaults
(CONCEPT 7.4)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, TypeVar

from pydantic import Field

from benethos_mailbox_common.paths import folders
from benethos_mailbox_common.settings import files

from .fields import attach_folders

APP = "benethos-mailbox-mcp"
# The layout of the repository, relative to the working directory.
ENV_FILE = f"config/{APP}/.env"
# Names another settings file, as --env-file does on the command line.
ENV_FILE_VARIABLE = "MAILBOX_MCP_ENV_FILE"
PREFIX = "MAILBOX_MCP_"
# The settings of the service's client, by the names the client reads.
SERVICE = {
    "service_url": "MAILBOX_SERVICE_URL",
    "service_token": "MAILBOX_SERVICE_TOKEN",
    "service_token_file": "MAILBOX_SERVICE_TOKEN_FILE",
    "service_allow_http": "MAILBOX_SERVICE_ALLOW_HTTP",
}

Transport = Literal["stdio", "streamable-http"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

S = TypeVar("S", bound=files.FileSettings)


def variable(name: str) -> str:
    """The name in the environment and the file of a setting, by its
    field, in every program alike. A name that is one already, such as
    an alias, comes back as it is."""
    if name.isupper():
        return name
    return SERVICE.get(name, f"{PREFIX}{name.upper()}")


def config_folder() -> Path:
    """The config folder of the operating system for this user."""
    return folders.system_folders(APP).config


def settings_file(env_file: Path | None = None) -> Path | None:
    """The file to read, first found first: ``env_file``, else the one
    ``MAILBOX_MCP_ENV_FILE`` names, which must exist. Else ``ENV_FILE`` in
    the working directory, else ``.env`` in the config folder of the
    operating system, when they exist."""
    env_file = folders.named_file(env_file, ENV_FILE_VARIABLE)
    if env_file is not None:
        if not env_file.is_file():
            raise FileNotFoundError(f"settings file {env_file} not found")
        return env_file.resolve()
    for candidate in (Path(ENV_FILE), config_folder() / ".env"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def load_settings(settings: type[S], env_file: Path | None, **given: object) -> S:
    """The settings of a program, ``given`` on the command line first. A
    value of None in ``given`` was not given."""
    named = {name: value for name, value in given.items() if value is not None}
    return files.load(settings, env_file, **_rebased(env_file, named))


class _Paths(files.FileSettings):
    """The settings that hold a path, read as they are written, so a
    relative one can count from the settings file before the settings are
    checked: a token's file is read while they are."""

    model_config = {
        "env_prefix": PREFIX,
        "env_ignore_empty": True,
        "populate_by_name": True,
    }

    bearer_token_file: str | None = None
    service_token_file: str | None = Field(
        default=None, alias=SERVICE["service_token_file"]
    )
    attach_dirs: str | None = None


def _rebased(env_file: Path | None, given: dict[str, object]) -> dict[str, object]:
    """``given`` with each relative path it does not name counted
    from the folder of ``env_file``. Without a file, and in the layout of
    the repository, paths count from the working directory and ``given``
    stays as it is."""
    if env_file is None or env_file.resolve() == Path(ENV_FILE).resolve():
        return given
    found = files.load(_Paths, env_file)
    moved = dict(given)
    for key in ("bearer_token_file", "service_token_file"):
        value = getattr(found, key)
        if key in given or not value or Path(value).is_absolute():
            continue
        # By the alias where there is one: given by the field's name, an
        # older pydantic-settings lets the file's value under the alias win.
        moved[SERVICE.get(key, key)] = env_file.parent / value
    if "attach_dirs" not in given and found.attach_dirs:
        moved["attach_dirs"] = _each_rebased(found.attach_dirs, env_file.parent)
    return moved


def _each_rebased(value: str, base: Path) -> object:
    """The folders of ``value``, each relative one counted from ``base``.
    A value ``attach_folders`` refuses stays as it is, for the settings to
    refuse with their rule."""
    try:
        listed = attach_folders(value)
    except ValueError:
        return value
    return [
        Path(each) if Path(each).expanduser().is_absolute() else base / each
        for each in listed
    ]
