"""No page of the suite reaches another host: the guard itself, in each
browser. The hosts here are names reserved for examples, and no name
server is asked for one."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import Error, Page

from .off_the_network import NoWayOut

AWAY = {
    "/away": "http://elsewhere.example/landed",
    "/away-by-tls": "https://elsewhere.example/landed",
    "/twice": "/away",
}


class _Pages(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the library's name
        away = AWAY.get(self.path)
        self.send_response(302 if away else 200)
        if away:
            self.send_header("Location", away)
        body = b"" if away else b'<img src="http://elsewhere.example/x.png">here'
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def base() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_a_page_gets_nothing_from_another_host(
    page: Page, base: str, no_way_out: NoWayOut
) -> None:
    page.goto(f"{base}/")
    page.wait_for_function("document.images[0].complete")
    assert page.evaluate("document.images[0].naturalWidth") == 0
    assert "here" in page.inner_text("body")
    assert no_way_out.taken() == ["http://elsewhere.example/x.png"]


@pytest.mark.parametrize(
    ("path", "asked"),
    [
        ("/away", "http://elsewhere.example/landed"),
        ("/away-by-tls", "elsewhere.example:443"),
        ("/twice", "http://elsewhere.example/landed"),
    ],
)
def test_a_redirect_leads_nowhere(
    page: Page, base: str, no_way_out: NoWayOut, path: str, asked: str
) -> None:
    with pytest.raises(Error):
        page.goto(f"{base}{path}")
    assert no_way_out.taken() == [asked]


def test_a_test_whose_page_asked_fails_with_the_address(
    page: Page, base: str, no_way_out: NoWayOut
) -> None:
    page.goto(f"{base}/")
    page.wait_for_function("document.images[0].complete")
    with pytest.raises(pytest.fail.Exception, match="http://elsewhere.example/x.png"):
        no_way_out.fail_for_what_was_asked()


def test_localhost_is_this_machine(page: Page, base: str, no_way_out: NoWayOut) -> None:
    page.goto(base.replace("127.0.0.1", "localhost") + "/")
    page.wait_for_function("document.images[0].complete")
    assert no_way_out.taken() == ["http://elsewhere.example/x.png"]
