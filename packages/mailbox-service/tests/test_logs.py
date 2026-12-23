"""The log of ``serve``: what reaches it, in which form."""

from __future__ import annotations

import json
import logging
import logging.config
import re
from typing import Any

import pytest
import uvicorn
from pydantic import ValidationError

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.log.lines import LEVELS, SOURCE_WIDTH
from benethos_mailbox_service import logs
from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.logbook import LogBook
from benethos_mailbox_service.data.models import Grant

from .conftest import ADMIN


def configure(level: str) -> None:
    logging.config.dictConfig(logs.log_config(level, colours=False))


async def test_a_sign_in_reaches_the_log(
    services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    configure("info")
    user = services.users.create_user(
        ADMIN, "Anna", [], [Grant(accounts=["*"], allow=["mail.read"])], ui_sign_in=True
    )
    await services.passwords.set_password(
        ADMIN, user.id, "correct horse battery staple"
    )
    await services.auth.sign_in(
        "Anna", "correct horse battery staple", source="10.0.0.1"
    )
    line = next(
        line
        for line in capsys.readouterr().err.splitlines()
        if "signed in to the UI" in line
    )
    when, _, rest = line.partition(" INFO     ")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d", when)
    assert rest.startswith("benethos_mailbox_service.activity.auth.signed_in: ")
    assert f"Anna ({user.id}) signed in to the UI from 10.0.0.1" in line


def test_the_level_names_what_the_service_writes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure("warning")
    service = logging.getLogger(f"{logs.PACKAGE}.domain.users")
    service.info("an info line")
    service.warning("a warning line")
    configure("debug")
    service.debug("a debug line")
    err = capsys.readouterr().err
    assert "an info line" not in err
    assert "WARNING  benethos_mailbox_service.domain.users: a warning line" in err
    assert "a debug line" in err


def test_a_changed_level_applies_to_the_next_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure("info")
    service = logging.getLogger(f"{logs.PACKAGE}.domain.users")
    service.debug("a line before the change")
    logs.set_level("debug")
    service.debug("a line after the change")
    assert logging.getLogger("uvicorn.error").isEnabledFor(logging.DEBUG)
    err = capsys.readouterr().err
    assert "a line before the change" not in err
    assert "a line after the change" in err


def test_libraries_speak_from_warning_on(capsys: pytest.CaptureFixture[str]) -> None:
    """httpx names every request with its URL at INFO, and a library at
    debug may echo what it sends to a server."""
    configure("debug")
    logging.getLogger("httpx").info("HTTP Request: GET https://example.org/?q=secret")
    logging.getLogger("imapclient").debug("> LOGIN user password")
    logging.getLogger("httpx").warning("a library warning")
    err = capsys.readouterr().err
    assert "q=secret" not in err and "LOGIN" not in err
    assert "a library warning" in err


def test_uvicorn_writes_to_the_same_stream(capsys: pytest.CaptureFixture[str]) -> None:
    configure("info")
    logging.getLogger("uvicorn.error").info("Application startup complete.")
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/health", "1.1", 200
    )
    err = capsys.readouterr().err
    assert "INFO     uvicorn.error: Application startup complete." in err
    assert 'uvicorn.access: 127.0.0.1:5000 - "GET /health HTTP/1.1" 200' in err


@pytest.mark.parametrize("level", sorted(LEVELS))
def test_every_level_of_the_settings_is_known(level: str) -> None:
    configure(level)
    assert logging.getLogger(logs.PACKAGE).level == LEVELS[level]


async def _requested(app: Any, target: str) -> None:
    """One request for ``target`` at an app as uvicorn hands it one."""
    path, _, query = target.partition("?")

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        return None

    scope = {
        "type": "http",
        "client": ("127.0.0.1", 5000),
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "headers": [],
    }
    await app(scope, receive, send)


async def _answers(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})


async def test_no_level_writes_a_request_as_it_came(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """At its own TRACE uvicorn writes the scope of every request, with
    the secret of a link and the query."""
    book = LogBook()
    config = uvicorn.Config(
        _answers,
        log_config=logs.log_config("trace", book, colours=False),
        log_level=logs.server_level("trace"),
        interface="asgi3",
        lifespan="off",
    )
    config.load()
    for level in ("trace", "info"):
        logs.set_level(level)
        await _requested(config.loaded_app, "/v1/links/s3cr3t?q=holiday")
        logging.getLogger("uvicorn.asgi").log(LEVELS["trace"], "a scope")
    assert capsys.readouterr().err == ""
    assert book.newest_first() == []
    # The service's own loggers do write at this level.
    logs.set_level("trace")
    logging.getLogger(logs.PACKAGE).log(LEVELS["trace"], "a line of the service")
    assert "a line of the service" in capsys.readouterr().err


# --- at a terminal --------------------------------------------------------------------


def test_a_terminal_gets_short_lines_in_colour(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logging.config.dictConfig(logs.log_config("info", colours=True))
    logging.getLogger(f"{logs.PACKAGE}.activity.auth.signed_in").info("anna signed in")
    logging.getLogger(f"{logs.PACKAGE}.main").warning("a warning")
    err = capsys.readouterr().err
    # One column for the source, wide enough for every activity.
    signed = "activity.auth.signed_in".ljust(SOURCE_WIDTH)
    main = "main".ljust(SOURCE_WIDTH)
    assert f"\033[32mINFO    \033[0m \033[36m{signed}\033[0m anna signed in" in err
    assert f"\033[33mWARNING \033[0m \033[36m{main}\033[0m a warning" in err
    assert re.search(
        r"\033\[2m\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d\033\[0m ", err
    )


@pytest.mark.parametrize(
    ("status", "shown"),
    [
        (200, "\033[32m200 OK"),
        (303, "\033[33m303 See Other"),
        (404, "\033[31m404 Not Found"),
    ],
)
def test_an_access_line_names_the_status_in_colour(
    capsys: pytest.CaptureFixture[str], status: int, shown: str
) -> None:
    logging.config.dictConfig(logs.log_config("info", colours=True))
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/ui", "1.1", status
    )
    err = capsys.readouterr().err
    http = "http".ljust(SOURCE_WIDTH)
    assert f"\033[36m{http}\033[0m GET /ui {shown}\033[0m" in err
    assert "\033[2m127.0.0.1:5000\033[0m" in err


def test_a_coloured_line_masks_secrets_and_keeps_a_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logging.config.dictConfig(logs.log_config("info", colours=True))
    redact.note("a-password-in-a-line")
    try:
        raise RuntimeError("echoed a-password-in-a-line")
    except RuntimeError:
        logging.getLogger(f"{logs.PACKAGE}.domain.sync").exception("a bug")
    err = capsys.readouterr().err
    assert "a-password-in-a-line" not in err
    assert "a bug\n  Traceback" in err and "RuntimeError: echoed ***" in err


@pytest.mark.parametrize(
    ("name", "short"),
    [
        (f"{logs.PACKAGE}.domain.auth", "domain.auth"),
        ("uvicorn.error", "uvicorn"),
        ("uvicorn.access", "http"),
        ("httpx", "httpx"),
    ],
)
def test_the_source_is_short(name: str, short: str) -> None:
    assert logs.source_of(name) == short


@pytest.mark.parametrize("colours", [False, True])
def test_an_access_line_leaves_out_the_query(
    capsys: pytest.CaptureFixture[str], colours: bool
) -> None:
    """A query holds what a person typed, such as the words of a search."""
    book = LogBook()
    logging.config.dictConfig(logs.log_config("info", book, colours=colours))
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "GET",
        "/v1/messages?q=holiday+plans&from=anna",
        "1.1",
        200,
    )
    err = capsys.readouterr().err
    assert "/v1/messages" in err and "holiday" not in err and "anna" not in err
    [entry] = book.newest_first()
    assert "/v1/messages" in entry.message and "holiday" not in entry.message


@pytest.mark.parametrize("colours", [False, True])
@pytest.mark.parametrize(
    "sent",
    ["/v1/links/{key}?x=1", "/v1/l%69nks/{key}", "/v1/links/s3%63r3t{key}"],
)
def test_an_access_line_masks_the_secret_of_a_link(
    capsys: pytest.CaptureFixture[str], colours: bool, sent: str
) -> None:
    """Whoever holds the path of a link fetches the attachment. uvicorn
    names the path as the client sent it, percent-encoded as well."""
    link_key = "s3cr3t" * 21
    book = LogBook()
    logging.config.dictConfig(logs.log_config("info", book, colours=colours))
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "GET",
        sent.format(key=link_key),
        "1.1",
        200,
    )
    err = capsys.readouterr().err
    assert "/v1/links/…" in err and "s3cr3t" not in err
    [entry] = book.newest_first()
    assert "s3cr3t" not in entry.message


def test_an_access_line_keeps_another_path_as_sent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logging.config.dictConfig(logs.log_config("info", colours=False))
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "GET",
        "/v1/messages/a%2Fb?q=holiday",
        "1.1",
        200,
    )
    assert "/v1/messages/a%2Fb " in capsys.readouterr().err


# --- as JSON for a log collector ------------------------------------------------------


def json_lines(err: str) -> list[dict[str, object]]:
    """Every line on stderr, each one JSON object."""
    return [json.loads(line) for line in err.splitlines()]


def test_as_json_every_line_is_one_object(capsys: pytest.CaptureFixture[str]) -> None:
    logging.config.dictConfig(logs.log_config("info", form="json"))
    logging.getLogger(f"{logs.PACKAGE}.domain.auth").info("signed in\nagain")
    logging.getLogger("uvicorn.error").info("Application startup complete.")
    service, server = json_lines(capsys.readouterr().err)
    assert service["source"] == f"{logs.PACKAGE}.domain.auth"
    assert (service["level"], service["message"]) == ("INFO", "signed in\nagain")
    assert server["source"] == "uvicorn.error"
    assert "\033" not in str(server)


def test_as_json_an_access_line_has_its_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Without the query, and the secret of a link masked."""
    link_key = "s3cr3t" * 21
    book = LogBook()
    logging.config.dictConfig(logs.log_config("info", book, form="json"))
    access = logging.getLogger("uvicorn.access")
    for path in ("/v1/messages?q=holiday", f"/v1/links/{link_key}?x=1"):
        access.info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", path, "1.1", 200
        )
    err = capsys.readouterr().err
    search, link = json_lines(err)
    assert search["source"] == "uvicorn.access"
    assert (search["method"], search["path"], search["status"]) == (
        "GET",
        "/v1/messages",
        200,
    )
    assert search["client"] == "127.0.0.1:5000"
    assert link["path"] == "/v1/links/…"
    assert "holiday" not in err and link_key not in err
    # The log page keeps its text.
    assert all(not entry.message.startswith("{") for entry in book.newest_first())


def test_the_lines_are_text_unless_asked() -> None:
    assert Settings(storage="memory").log_format == "text"
    assert Settings(storage="memory", log_format="JSON").log_format == "json"
    with pytest.raises(ValidationError):
        Settings(storage="memory", log_format="xml")


def test_a_line_kept_for_the_page_holds_a_part_of_a_long_one() -> None:
    """The start and the end, of the message and of its traceback. A secret
    is masked before the cut, which could leave a part of it."""
    book = LogBook()
    hidden = "a-secret-noted-before"
    redact.note(hidden)
    logger = logging.getLogger("a.library")
    logger.addHandler(book)
    try:
        raise ValueError("x" * 1_000_000 + hidden)
    except ValueError:
        logger.exception("begins %s ends", "y" * 1_000_000)
    finally:
        logger.removeHandler(book)
    [entry] = book.newest_first()
    message, _, trace = entry.message.partition("\n")
    assert len(entry.message) < 17_000
    assert message.startswith("begins yyy") and message.endswith("yyy ends")
    assert trace.startswith("Traceback") and "characters …" in trace
    assert hidden not in entry.message
