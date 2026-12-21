"""The settings of the MCP server: the names under ``MAILBOX_MCP_``, the
optional settings file and the folder of the system, and the values
read from them."""

from __future__ import annotations

from . import config
from .config import (
    APP,
    ENV_FILE,
    ENV_FILE_VARIABLE,
    PER_CALLER,
    LogLevel,
    Settings,
    Transport,
    load_settings,
    settings_file,
    variable,
)

__all__ = [
    "APP",
    "ENV_FILE",
    "ENV_FILE_VARIABLE",
    "LogLevel",
    "PER_CALLER",
    "Settings",
    "Transport",
    "config",
    "load_settings",
    "settings_file",
    "variable",
]
