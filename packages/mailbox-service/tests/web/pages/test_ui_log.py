"""The service log in the configuration UI, for the admin alone."""

from __future__ import annotations

import html
import logging
import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_common.log import redact
from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.logbook import KEPT, REQUESTS, LogBook
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.system.servicelog import ServiceLog
from benethos_mailbox_service.errors import BadRequestError, ForbiddenError
from benethos_mailbox_service.logs import source_of

from ...conftest import ADMIN, CHEAP, browser_admin, browser_user
from ...ui_helpers import sign_in

SERVICE = logging.getLogger("benethos_mailbox_service.domain.users")


@pytest.fixture
def book() -> LogBook:
    """The lines behind the page, fed by the service's loggers at info,
    their sources named as ``serve`` names them."""
    book = LogBook(source=source_of)
    package = logging.getLogger("benethos_mailbox_service")
    package.addHandler(book)
    package.setLevel(logging.INFO)
    return book


@pytest.fixture
def logged(book: LogBook) -> Iterator[tuple[TestClient, Services]]:
    settings = Settings()
    services = build_services(settings, password_hasher=CHEAP, logbook=book)
    with TestClient(create_app(settings, services)) as client:
        yield client, services


def test_the_admin_reads_the_log(logged: tuple[TestClient, Services]) -> None:
    client, services = logged
    sign_in(client, *browser_admin(services))
    assert 'href="/ui/log"' in client.get("/ui").text
    page = client.get("/ui/log").text
    assert 'href="/ui/log" class="active"' in page
    # The page shows its own reader's sign-in, to the millisecond.
    assert "signed in to the UI" in page
    assert re.search(
        r'<td class="date mono">'
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d</td>",
        page,
    )
    # The source as the console names it, without the package.
    assert '<td class="mono">activity.auth.signed_in</td>' in page
    assert "benethos_mailbox_service.activity" not in page


def test_the_log_is_for_the_admin_alone(logged: tuple[TestClient, Services]) -> None:
    client, services = logged
    sign_in(client, *browser_user(services, service=["users.manage"]))
    assert 'href="/ui/log"' not in client.get("/ui").text
    assert client.get("/ui/log").status_code == 403


def test_the_filter_bar_narrows_the_lines(logged: tuple[TestClient, Services]) -> None:
    client, services = logged
    sign_in(client, *browser_admin(services))
    SERVICE.info("an ordinary line about anna")
    SERVICE.warning("a warning about bert")
    warnings = client.get("/ui/log", params={"level": "warning"}).text
    assert "a warning about bert" in warnings
    assert "an ordinary line about anna" not in warnings
    searched = client.get("/ui/log", params={"text": "ANNA"}).text
    assert "an ordinary line about anna" in searched
    assert "a warning about bert" not in searched


def test_the_log_leaves_out_the_lines_of_requests_on_a_flag(
    logged: tuple[TestClient, Services], book: LogBook
) -> None:
    """Each request writes a line of uvicorn, the page's own files too.
    The flag leaves them out and keeps every other line, at any level."""
    client, services = logged
    sign_in(client, *browser_admin(services))
    access = logging.getLogger("uvicorn.access")
    level = access.level
    access.addHandler(book)
    access.setLevel(logging.INFO)
    try:
        access.info("%s - %s %s HTTP/%s %d", "127.0.0.1", "GET", "/ui/a", "1.1", 304)
    finally:
        access.removeHandler(book)
        access.setLevel(level)
    SERVICE.info("an ordinary line about anna")
    page = client.get("/ui/log").text
    assert "GET /ui/a" in page
    assert '<td class="mono">http</td>' in page
    assert 'placeholder="Search the message and the source"' in page
    assert 'name="no_requests" value="1"' in page
    quiet = client.get("/ui/log", params={"no_requests": "1"}).text
    assert "GET /ui/a" not in quiet
    assert "an ordinary line about anna" in quiet
    assert "without requests" in quiet


def test_the_log_pages_newest_first(logged: tuple[TestClient, Services]) -> None:
    client, services = logged
    sign_in(client, *browser_admin(services))
    for n in range(60):
        SERVICE.info("line number %03d", n)
    first = client.get("/ui/log", params={"text": "line number"}).text
    assert first.index("line number 059") < first.index("line number 010")
    assert "line number 009" not in first
    older = re.search(r'<a class="btn small" href="([^"]+)">Older</a>', first)
    assert older is not None
    second = client.get(html.unescape(older.group(1))).text
    assert "line number 009" in second and "line number 059" not in second
    assert ">Newest</a>" in second


def test_a_secret_in_a_line_is_masked(logged: tuple[TestClient, Services]) -> None:
    client, services = logged
    sign_in(client, *browser_admin(services))
    redact.note("an-account-password")
    SERVICE.warning("the server echoed an-account-password")
    page = client.get("/ui/log").text
    assert "an-account-password" not in page
    assert "the server echoed ***" in page


def test_a_traceback_is_kept(book: LogBook) -> None:
    try:
        raise RuntimeError("it broke")
    except RuntimeError:
        SERVICE.exception("a bug")
    [line] = book.newest_first()
    assert line.level == "ERROR"
    assert line.message.startswith("a bug\nTraceback")
    assert "RuntimeError: it broke" in line.message


def test_the_domain_refuses_what_it_cannot_read(services: Services) -> None:
    log = ServiceLog(LogBook())
    with pytest.raises(BadRequestError, match="no log level loud"):
        log.lines(ADMIN, level="loud")
    with pytest.raises(BadRequestError, match="invalid cursor"):
        log.lines(ADMIN, cursor="yesterday")
    user = services.users.create_user(
        ADMIN, "reader", [], [Grant(accounts=["*"], allow=["mail.read"])]
    )
    with pytest.raises(ForbiddenError):
        log.lines(services.auth.access_of(user.id))


def test_only_the_newest_lines_are_kept() -> None:
    book = LogBook(kept=3)
    logger = logging.getLogger("benethos_mailbox_service.test.kept")
    logger.addHandler(book)
    logger.setLevel(logging.INFO)
    for n in range(5):
        logger.info("line %d", n)
    assert [line.message for line in book.newest_first()] == [
        "line 4",
        "line 3",
        "line 2",
    ]
    logger.removeHandler(book)


def test_requests_push_out_no_other_line(caplog: pytest.LogCaptureFixture) -> None:
    book = LogBook()
    SERVICE.addHandler(book)
    access = logging.getLogger(REQUESTS)
    caplog.set_level(logging.INFO, logger=REQUESTS)
    access.addHandler(book)
    try:
        SERVICE.warning("before the requests")
        for n in range(KEPT + 1):
            access.info("request %d", n)
        SERVICE.warning("after them")
    finally:
        SERVICE.removeHandler(book)
        access.removeHandler(book)
    kept = [line.message for line in book.newest_first()]
    assert len(kept) == KEPT + 2
    # In their order, whichever store holds them.
    assert kept[:2] == ["after them", f"request {KEPT}"]
    assert kept[-2:] == ["request 1", "before the requests"]
    shown = ServiceLog(book).lines(ADMIN, requests=False).items
    assert [line.message for line in shown] == ["after them", "before the requests"]


def test_the_log_shows_its_times_in_the_zone_of_the_page(
    logged: tuple[TestClient, Services],
) -> None:
    client, services = logged
    sign_in(client, *browser_admin(services))
    client.cookies.set("mailbox_ui_zone", "Asia/Kathmandu", path="/ui")
    page = client.get("/ui/log").text
    times = re.findall(r'<td class="date mono">(\d{4}-\d\d-\d\dT[^<]+)</td>', page)
    assert times and all(t.endswith("+05:45") for t in times)
