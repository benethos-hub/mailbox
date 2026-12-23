"""The log of ``serve``: one stream and one format for uvicorn and the
service.

Without its own configuration uvicorn sets up only its loggers. The
service's records then had no handler: below WARNING they were dropped,
above they came without time or source. Libraries log from WARNING on,
so a debug level shows the service without the IMAP commands of a
library. The lines are those of ``benethos_mailbox_common.log.lines``, a
secret the service holds masked in every one: text, or with
``MAILBOX_SERVICE_LOG_FORMAT=json`` one JSON object each. The access
line of uvicorn is the service's own, and its fields in a JSON line.
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any
from urllib.parse import unquote

from benethos_mailbox_common.log import lines

from .web.urls import logged_path

PACKAGE = __name__.rpartition(".")[0]
# As uvicorn colours a status: 2xx green, 3xx yellow, 4xx red, 5xx bold.
_STATUS_COLOURS = {1: "", 2: "\033[32m", 3: "\033[33m", 4: "\033[31m", 5: "\033[1;31m"}
# The access line of uvicorn: client, method, path, HTTP version, status.
_ACCESS_ARGS = 5


def source_of(name: str) -> str:
    """The source of a line as the console names it: ``domain.auth``."""
    return lines.short_source(name, PACKAGE)


def _access_args(record: logging.LogRecord) -> tuple[object, ...] | None:
    """The arguments of an access line of uvicorn: client, method, path,
    version and status. None for any other record."""
    if record.name != "uvicorn.access" or not isinstance(record.args, tuple):
        return None
    if len(record.args) != _ACCESS_ARGS:
        return None
    return record.args


def _access(record: logging.LogRecord) -> str | None:
    """An access line of uvicorn on a terminal: method, path, the status
    in colour, the client. None for any other record."""
    args = _access_args(record)
    if args is None:
        return None
    client, method, path, _, status = args
    if not isinstance(status, int):
        return None
    try:
        phrase = HTTPStatus(status).phrase
    except ValueError:
        phrase = ""
    colour = _STATUS_COLOURS.get(status // 100, "")
    reset, dim = lines.RESET, lines.DIM
    return f"{method} {path} {colour}{status} {phrase}{reset} {dim}{client}{reset}"


def _access_fields(record: logging.LogRecord) -> dict[str, object] | None:
    """An access line of uvicorn as fields of a JSON line: method, path,
    status, client. None for any other record."""
    args = _access_args(record)
    if args is None:
        return None
    client, method, path, _, status = args
    return {"method": method, "path": path, "status": status, "client": client}


class WithoutQuery(logging.Filter):
    """An access line with the path of the request alone. Its query holds
    what a person typed, such as search terms, and the path of a link its
    secret, which is masked (docs/mailbox-service/LOGGING.md section 4)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == _ACCESS_ARGS:
            path = args[2]
            if isinstance(path, str):
                bare = path.partition("?")[0]
                # uvicorn names the path as the client sent it. A link
                # is masked by the path it reaches, also when encoded.
                masked = logged_path(unquote(bare))
                shown = bare if masked == unquote(bare) else masked
                record.args = (*args[:2], shown, *args[3:])
        return True


# uvicorn's own loggers. ``uvicorn.asgi`` writes at TRACE alone.
_SERVER = ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi")


def server_level(level: str) -> int:
    """The level of uvicorn's loggers, never below ``DEBUG``. At TRACE it
    writes the path and the query of every request as they came, past
    ``WithoutQuery``: the secret of a link, a code, search terms."""
    return max(lines.LEVELS[level.lower()], logging.DEBUG)


def set_level(level: str) -> None:
    """The level of the service's loggers and uvicorn's, as ``log_config``
    set them, changed while the service runs."""
    logging.getLogger(PACKAGE).setLevel(lines.LEVELS[level.lower()])
    for name in _SERVER:
        logging.getLogger(name).setLevel(server_level(level))


def log_config(
    level: str,
    book: logging.Handler | None = None,
    colours: bool | None = None,
    form: str = "text",
) -> dict[str, Any]:
    """The configuration for ``uvicorn.run(log_config=...)``, as
    ``logging.config.dictConfig`` takes it. ``book`` keeps the newest
    lines for the log page as well. ``colours`` gives the compact lines
    of ``Console``, by default on a terminal, with the access line of
    ``_access``. Elsewhere, in a container log or the journal, each line
    is plain text. ``form`` ``json`` writes each line on stderr as one
    JSON object instead, an access line with its fields, and no colours.
    The log page keeps its text."""
    number = lines.LEVELS[level.lower()]
    line_format: dict[str, Any] = (
        {"()": lines.Json, "fields_of": _access_fields}
        if form == "json"
        else {
            "()": lines.formatter,
            "package": PACKAGE,
            "colours": colours,
            "line_of": _access,
        }
    )
    handlers: dict[str, Any] = {
        "stderr": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "stream": "ext://sys.stderr",
        }
    }
    if book is not None:
        handlers["book"] = {"()": lambda: book}
    levels = {PACKAGE: number, **dict.fromkeys(_SERVER, server_level(level))}
    loggers: dict[str, Any] = {
        name: {"level": of_name, "handlers": [], "propagate": True}
        for name, of_name in levels.items()
    }
    loggers["uvicorn.access"]["filters"] = ["without_query"]
    return {
        "version": 1,
        "disable_existing_loggers": False,
        # uvicorn sets the colours of these two by name when asked to.
        "formatters": {"default": line_format, "access": line_format},
        "filters": {"without_query": {"()": WithoutQuery}},
        "handlers": handlers,
        "root": {"level": logging.WARNING, "handlers": list(handlers)},
        "loggers": loggers,
    }
