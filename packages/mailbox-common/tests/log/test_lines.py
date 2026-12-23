"""The lines of a log: the time, the colours, the source, the masking."""

from __future__ import annotations

import io
import json
import logging
import re
import sys
from collections.abc import Iterator
from datetime import datetime

import pytest

from benethos_mailbox_common.log import lines, redact
from benethos_mailbox_common.log.lines import (
    FORMAT,
    LEVELS,
    SOURCE_WIDTH,
    Console,
    Json,
    Redacting,
    colours_wanted,
    formatter,
    short_source,
    to_stream,
)
from benethos_mailbox_common.values import text

PACKAGE = "benethos_x"


def _record(
    name: str = f"{PACKAGE}.server", message: str = "started"
) -> logging.LogRecord:
    record = logging.makeLogRecord(
        {"created": 1790590342.1239, "name": name, "msg": message}
    )
    record.levelname = "INFO"
    record.levelno = logging.INFO
    return record


def test_every_line_writes_the_time_alike() -> None:
    """ISO 8601, local, to the millisecond, with the offset: the plain
    line and the terminal alike."""
    record = _record()
    local = datetime.fromtimestamp(1790590342.1239).astimezone()
    offset = local.isoformat()[-6:]
    expected = f"{local:%Y-%m-%dT%H:%M:%S}.123{offset}"
    assert Redacting().formatTime(record) == expected
    assert Console().formatTime(record) == expected


def test_a_plain_line_names_the_time_the_level_and_the_source() -> None:
    line = Redacting().format(_record())
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.123[+-]\d\d:\d\d INFO     "
        rf"{PACKAGE}\.server: started",
        line,
    )
    assert Redacting()._fmt == FORMAT


def test_a_terminal_line_is_short_and_in_colour() -> None:
    line = Console(PACKAGE).format(_record())
    server = "server".ljust(SOURCE_WIDTH)
    assert f"\033[32mINFO    \033[0m \033[36m{server}\033[0m started" in line


def test_a_program_gives_its_own_text_for_its_own_lines() -> None:
    def own(record: logging.LogRecord) -> str | None:
        return "own text" if record.name == "special" else None

    console = Console(PACKAGE, own)
    assert console.format(_record("special")).endswith(" own text")
    assert console.format(_record()).endswith(" started")


@pytest.mark.parametrize("make", [Redacting, lambda: Console(PACKAGE)])
def test_a_line_masks_a_noted_secret_in_a_traceback_too(make: type[Redacting]) -> None:
    redact.note("a-password-in-a-line")
    record = _record(message="echoed a-password-in-a-line")
    try:
        raise RuntimeError("raised a-password-in-a-line")
    except RuntimeError:
        record.exc_info = sys.exc_info()
    line = make().format(record)
    assert "a-password-in-a-line" not in line
    assert "echoed ***" in line and "RuntimeError: raised ***" in line


@pytest.mark.parametrize(
    ("name", "short"),
    [
        (f"{PACKAGE}.domain.auth", "domain.auth"),
        ("uvicorn.error", "uvicorn"),
        ("uvicorn.access", "http"),
        ("httpx", "httpx"),
    ],
)
def test_the_source_is_short(name: str, short: str) -> None:
    assert short_source(name, PACKAGE) == short


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_colours_on_a_terminal_unless_no_color(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys, "stderr", Terminal())
    assert colours_wanted()
    assert isinstance(formatter(PACKAGE), Console)
    monkeypatch.setenv("NO_COLOR", "1")
    assert not colours_wanted()
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    assert not colours_wanted()
    assert type(formatter(PACKAGE)) is Redacting


def test_an_empty_no_color_leaves_the_colours_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """no-color.org: only a value that is not empty turns them off."""
    monkeypatch.setenv("NO_COLOR", "")
    assert colours_wanted(Terminal())
    monkeypatch.setenv("NO_COLOR", "1")
    assert not colours_wanted(Terminal())


def test_the_colours_follow_the_stream_given(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    assert colours_wanted(Terminal())
    monkeypatch.setattr(sys, "stderr", Terminal())
    assert not colours_wanted(io.StringIO())


FORGED = "gone\n2026-01-01T00:00:00.000+00:00 INFO     benethos_x.audit: signed in"


@pytest.mark.parametrize("make", [Redacting, lambda: Console(PACKAGE)])
def test_no_text_of_a_stranger_starts_a_line(make: type[Redacting]) -> None:
    """A server may answer with a line break and a line of our own form,
    or with a command of a terminal."""
    record = _record(message="the server said %s")
    record.args = (f"{FORGED}\x1b[2J\u2028\u202e",)
    try:
        raise RuntimeError(f"{FORGED}\r\x1b[2J")
    except RuntimeError:
        record.exc_info = sys.exc_info()
    first, *rest = make().format(record).split("\n")
    assert r"gone\n2026-01-01" in first and r"\x1b[2J\u2028\u202e" in first
    assert rest[0] == "  Traceback (most recent call last):"
    assert all(line.startswith("  ") for line in rest)
    assert any(line.startswith("  2026-01-01") for line in rest)
    assert "\x1b[2J" not in "".join([first, *rest]) and "\r" not in "".join(rest)


@pytest.mark.parametrize("make", [Redacting, lambda: Console(PACKAGE)])
def test_a_stack_stands_under_its_line(make: type[Redacting]) -> None:
    record = _record()
    record.stack_info = "Stack (most recent call last):\n  File x"
    assert (
        make()
        .format(record)
        .endswith("started\n  Stack (most recent call last):\n    File x")
    )


def test_a_secret_with_a_line_break_is_masked_in_a_line() -> None:
    redact.note("first-half\nsecond-half")
    line = Redacting().format(_record(message="key first-half\nsecond-half"))
    assert line.endswith("key ***")


def test_a_json_line_is_one_line_with_its_fields() -> None:
    record = _record(message="first\nsecond")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record.exc_info = sys.exc_info()
    line = Json().format(record)
    assert "\n" not in line
    found = json.loads(line)
    assert found["time"] == Redacting().formatTime(record)
    assert (found["level"], found["source"]) == ("INFO", f"{PACKAGE}.server")
    assert found["message"] == "first\nsecond"
    assert found["traceback"].endswith("RuntimeError: boom")


def test_a_json_line_holds_no_character_a_line_must_not() -> None:
    """For a reader that breaks lines where Unicode does, for a terminal,
    and for a stream that takes no half of a surrogate pair."""
    strange = "a\x9b2J\u202egnp.exe\u2028NEXT\x85LINE \x7f\ud83d end"
    line = Json(lambda _: {"path": strange}).format(_record(message=strange))
    assert len(line.splitlines()) == 1
    assert not set("\x9b\u202e\u2028\x85\x7f\ud83d") & set(line)
    found = json.loads(line)
    assert (found["message"], found["path"]) == (strange, strange)
    assert line.encode("utf-8")


def test_a_line_escapes_what_the_group_values_escapes() -> None:
    """The class stands twice, since a group imports no other but
    ``times``. ``escaped`` is held to Unicode's own categories."""
    assert lines._UNSAFE.pattern == text._UNSAFE.pattern


def test_a_json_line_without_a_traceback_has_no_such_field() -> None:
    assert "traceback" not in json.loads(Json().format(_record()))


def test_a_json_line_holds_the_stack_of_a_record() -> None:
    record = _record()
    record.stack_info = "Stack (most recent call last):\n  File x"
    assert json.loads(Json().format(record))["stack"] == record.stack_info
    assert "stack" not in json.loads(Json().format(_record()))


def test_a_program_adds_fields_but_replaces_none() -> None:
    def fields(record: logging.LogRecord) -> dict[str, object] | None:
        return {"status": 200, "message": "not this"} if record.name == "x" else None

    found = json.loads(Json(fields).format(_record("x")))
    assert (found["status"], found["message"]) == (200, "started")
    assert "status" not in json.loads(Json(fields).format(_record()))


def test_a_json_line_masks_a_secret_before_encoding_it() -> None:
    """JSON writes a quote, a backslash and a line break anew: masking
    the finished line would miss a secret holding one."""
    secret = 'pa"ss\\wörd\nline'
    redact.note(secret)
    record = _record(message=f"echoed {secret}")
    try:
        raise RuntimeError(f"raised {secret}")
    except RuntimeError:
        record.exc_info = sys.exc_info()
    line = Json(lambda _: {"path": f"/x/{secret}"}).format(record)
    found = json.loads(line)
    assert found["message"] == "echoed ***"
    assert found["traceback"].endswith("RuntimeError: raised ***")
    assert found["path"] == "/x/***"
    assert "wörd" not in line


def test_a_json_line_masks_a_secret_in_the_arguments() -> None:
    redact.note("an-argument-secret")
    record = _record(message="sent %s")
    record.args = ("an-argument-secret",)
    assert json.loads(Json().format(record))["message"] == "sent ***"


@pytest.fixture
def log_as_before() -> Iterator[list[logging.Handler]]:
    """The handlers before the test, put back after it with the levels."""
    root, own = logging.getLogger(), logging.getLogger(PACKAGE)
    handlers, levels = list(root.handlers), (root.level, own.level)
    yield handlers
    root.handlers[:] = handlers
    root.setLevel(levels[0])
    own.setLevel(levels[1])


@pytest.mark.parametrize("name", [*LEVELS, *map(str.upper, LEVELS)])
def test_to_stream_takes_every_level_by_its_name(
    name: str, log_as_before: list[logging.Handler]
) -> None:
    to_stream(PACKAGE, name, stream=io.StringIO())
    assert logging.getLogger(PACKAGE).level == LEVELS[name.lower()]


def test_to_stream_names_the_levels_it_knows(
    log_as_before: list[logging.Handler],
) -> None:
    with pytest.raises(ValueError, match="'loud': one of critical, .*, trace"):
        to_stream(PACKAGE, "loud", stream=io.StringIO())
    assert logging.getLogger().handlers == log_as_before


def test_to_stream_holds_a_library_at_warning_and_replaces_itself(
    log_as_before: list[logging.Handler],
) -> None:
    root = logging.getLogger()
    first, second = io.StringIO(), io.StringIO()
    to_stream(PACKAGE, "debug", stream=first, colours=False)
    handler = to_stream(PACKAGE, "debug", stream=second, colours=False)
    logging.getLogger(f"{PACKAGE}.server").debug("own line")
    logging.getLogger("some_library").info("library line")
    logging.getLogger("some_library").warning("library warning")
    assert [h for h in root.handlers if h not in log_as_before] == [handler]
    assert root.level == logging.WARNING
    assert first.getvalue() == ""
    written = second.getvalue()
    assert "own line" in written and "library warning" in written
    assert "library line" not in written
