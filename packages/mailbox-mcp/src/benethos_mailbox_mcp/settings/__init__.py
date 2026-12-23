"""The settings of the MCP server: the names under ``MAILBOX_MCP_``, the
optional settings file and the folder of the system, the settings every
program shares and the kinds of value they hold, and which settings are
set at all."""

from __future__ import annotations

from . import config
from .base import FILE_BYTES, MAX_FILE_BYTES, Base
from .config import (
    APP,
    ENV_FILE,
    ENV_FILE_VARIABLE,
    LogLevel,
    Transport,
    load_settings,
    settings_file,
    variable,
)
from .fields import (
    Folders,
    ascii_host,
    attach_addresses,
    folders_of_their_own,
    public,
    read_token,
)
from .seen import CALLERS, Seen, seen

__all__ = [
    "APP",
    "Base",
    "CALLERS",
    "ENV_FILE",
    "ENV_FILE_VARIABLE",
    "FILE_BYTES",
    "Folders",
    "LogLevel",
    "MAX_FILE_BYTES",
    "Seen",
    "Transport",
    "ascii_host",
    "attach_addresses",
    "config",
    "folders_of_their_own",
    "load_settings",
    "public",
    "read_token",
    "seen",
    "settings_file",
    "variable",
]
