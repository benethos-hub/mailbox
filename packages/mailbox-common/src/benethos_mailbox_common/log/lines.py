"""The lines of a log, alike in every program of Mailbox
(docs/mailbox-service/LOGGING.md 6.9): the time, the level, where a line comes from and
the message, a noted secret masked (``redact``).

On a terminal a line is short and in colour, elsewhere, in a container
log or the journal, plain text. A program may write each line as one
JSON object instead (``Json``), for a log collector. What a program
logs, and its own kinds of lines such as the access line of a web
server, stay its own: it hands ``Console`` a ``line_of`` and ``Json`` a
``fields_of`` for them.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from collections.abc import Callable
from datetime import datetime
from typing import TextIO

from benethos_mailbox_common.times import stamps

from . import redact

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
# As uvicorn names them. Its trace level is below debug.
LEVELS = {
    "critical": logging.CRITICAL,
    "error": logging.ERROR,
    "warning": logging.WARNING,
    "info": logging.INFO,
    "debug": logging.DEBUG,
    "trace": 5,
}

# ANSI colours, for a terminal only.
RESET = "\033[0m"
DIM = "\033[2m"
_LEVEL_COLOURS = {
    logging.DEBUG: "\033[34m",
    logging.INFO: "\033[32m",
    logging.WARNING: "\033[33m",
    logging.ERROR: "\033[31m",
    logging.CRITICAL: "\033[1;31m",
}
_SOURCE = "\033[36m"
# The column of the source: the longest name of an activity of the
# service, ``activity.<area>.<name>``, has 32 characters
# (docs/mailbox-service/LOGGING.md 7.2).
SOURCE_WIDTH = 32
# What a line must not hold as it is, for a server or a mail may have
# written it: every control character, which starts a line of its own or
# moves the cursor of a terminal, the line breaks beyond ASCII, the marks
# that turn the text around, and a lone surrogate. As ``escaped`` of the
# group ``values`` has it, which this group does not import.
_UNSAFE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2028\u2029"
    r"\u2066-\u2069\ud800-\udfff]"
)
# Before each line of a traceback, so no text of an exception starts a
# line as a record does.
_INDENT = "  "

# A program's own text for a record, None for the message as it is.
LineOf = Callable[[logging.LogRecord], str | None]
# A program's own fields of a record in a JSON line, None for none.
FieldsOf = Callable[[logging.LogRecord], dict[str, object] | None]


def colours_wanted(stream: TextIO | None = None) -> bool:
    """Colours when ``stream``, stderr when None, is a terminal, unless
    ``NO_COLOR`` is set to a value that is not empty (no-color.org)."""
    target = sys.stderr if stream is None else stream
    return target.isatty() and not os.environ.get("NO_COLOR")


def short_source(name: str, package: str) -> str:
    """``domain.auth`` for the loggers of ``package``, ``http`` for the
    access log of uvicorn, ``uvicorn`` for the server."""
    if name == "uvicorn.access":
        return "http"
    if name.startswith("uvicorn"):
        return "uvicorn"
    return name.removeprefix(f"{package}.")


class Redacting(logging.Formatter):
    """Each record on a line of its own, a noted secret masked: in the
    message, its arguments and a traceback alike. A line break or another
    control character is written as its escape, and a traceback stands
    indented under its line. The time as every line writes it (``to_log``
    of ``times.stamps``)."""

    def __init__(self, fmt: str = FORMAT) -> None:
        super().__init__(fmt)

    def format(self, record: logging.LogRecord) -> str:
        record.message = _single(record.getMessage())
        record.asctime = self.formatTime(record)
        return self.formatMessage(record) + self._under(record)

    def _under(self, record: logging.LogRecord) -> str:
        """The traceback and the stack of a record, a line each."""
        found = self.formatException(record.exc_info) if record.exc_info else ""
        if record.stack_info:
            found += f"\n{self.formatStack(record.stack_info)}"
        lines = redact.redact(found).strip("\n").split("\n") if found else []
        return "".join(f"\n{_INDENT}{_single(line)}" for line in lines)

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return stamps.to_log(datetime.fromtimestamp(record.created).astimezone())


def _single(text: str) -> str:
    """``text`` on one line, a noted secret masked first: escaped, one with
    a line break would not be found."""
    return _UNSAFE.sub(
        lambda found: found.group().encode("unicode_escape").decode(),
        redact.redact(text),
    )


class Console(Redacting):
    """A line for a person at a terminal: the time dim, the level in
    colour, the source short (``short_source`` of ``package``), and the
    text ``line_of`` gives, else the message. The time as in every other
    line."""

    def __init__(self, package: str = "", line_of: LineOf | None = None) -> None:
        super().__init__()
        self._package = package
        self._line_of = line_of

    def format(self, record: logging.LogRecord) -> str:
        colour = _LEVEL_COLOURS.get(record.levelno, "")
        source = short_source(record.name, self._package)
        head = (
            f"{DIM}{self.formatTime(record)}{RESET} "
            f"{colour}{record.levelname:<8}{RESET} "
            f"{_SOURCE}{source:<{SOURCE_WIDTH}}{RESET} "
        )
        own = self._line_of(record) if self._line_of is not None else None
        text = redact.redact(own) if own else _single(record.getMessage())
        return head + text + self._under(record)


class Json(Redacting):
    """Each line as one JSON object, for a log collector: ``time`` as
    every line writes it, ``level``, ``source`` (the logger's whole
    name), ``message``, ``traceback`` and ``stack`` where there is one,
    and the fields ``fields_of`` gives, which never replace these. A
    noted secret is masked in each text before it is encoded, since JSON
    writes quotes, backslashes and line breaks anew. What the other lines
    write as an escape is one of JSON's here, so whoever reads the line
    gets the character back."""

    def __init__(self, fields_of: FieldsOf | None = None) -> None:
        super().__init__()
        self._fields_of = fields_of

    def format(self, record: logging.LogRecord) -> str:
        found: dict[str, object] = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "source": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            found["traceback"] = self.formatException(record.exc_info)
        if record.stack_info:
            found["stack"] = self.formatStack(record.stack_info)
        own = self._fields_of(record) if self._fields_of is not None else None
        for key, value in (own or {}).items():
            found.setdefault(key, value)
        masked = {
            key: redact.redact(value) if isinstance(value, str) else value
            for key, value in found.items()
        }
        line = json.dumps(masked, ensure_ascii=False)
        # Each stands within a string, for JSON has none of them outside.
        return _UNSAFE.sub(lambda at: f"\\u{ord(at.group()):04x}", line)


def formatter(
    package: str, *, colours: bool | None = None, line_of: LineOf | None = None
) -> logging.Formatter:
    """``Console`` where ``colours`` is true, by default on a terminal,
    else the plain ``Redacting``."""
    if colours is None:
        colours = colours_wanted()
    return Console(package, line_of) if colours else Redacting()


# Marks the handler ``to_stream`` installed, so a second call replaces it
# rather than printing every line twice.
_MARK = "_mailbox_lines_to_stream"


def to_stream(
    package: str,
    level: str | int,
    *,
    stream: TextIO | None = None,
    colours: bool | None = None,
    line_of: LineOf | None = None,
) -> logging.Handler:
    """One handler on ``stream``, stderr by default, the root at WARNING
    and ``package`` at ``level``, a number or a name of ``LEVELS`` in
    either case: the lines of a library from WARNING on, whatever the
    level says. ``colours`` defaults to whether the stream is a terminal.
    A second call replaces the handler of the first."""
    number = LEVELS.get(level.lower()) if isinstance(level, str) else level
    if number is None:
        raise ValueError(f"unknown level {level!r}: one of {', '.join(LEVELS)}")
    target = stream or sys.stderr
    if colours is None:
        colours = colours_wanted(target)
    handler = logging.StreamHandler(target)
    handler.setFormatter(formatter(package, colours=colours, line_of=line_of))
    setattr(handler, _MARK, True)
    root = logging.getLogger()
    for old in [h for h in root.handlers if getattr(h, _MARK, False)]:
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(logging.WARNING)
    logging.getLogger(package).setLevel(number)
    return handler
