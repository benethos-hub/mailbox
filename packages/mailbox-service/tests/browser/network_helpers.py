"""The browsers of the suite reach this machine alone.

A browser is a process of its own, so the guard of the root ``conftest.py``
does not hold it. Every browser is started with ``NoWayOut`` as its proxy,
which this machine's own addresses pass by. Whatever else a page asks for
ends there, a hop of a redirect and an address over HTTPS among it, which
the routes of Playwright do not see. No name is looked up: that is the
proxy's to do. It answers nothing and keeps the address, and the test
fails with it.
"""

from __future__ import annotations

import socketserver
import threading
from typing import Any

import pytest

# What passes the proxy by.
HERE = "127.0.0.1,localhost"


class _Asked(socketserver.StreamRequestHandler):
    """One request: its first line names the address, whole for HTTP, the
    host and the port for HTTPS. The connection ends without an answer."""

    server: NoWayOut

    def handle(self) -> None:
        line = self.rfile.readline(4096).decode("latin-1").split()
        self.server.asked.append(line[1] if len(line) > 1 else "an unknown address")


class NoWayOut(socketserver.ThreadingTCPServer):
    """A proxy that lets nothing through. ``asked``: every address."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Asked)
        self.asked: list[str] = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def options(self) -> dict[str, Any]:
        """What a browser is launched with."""
        server = f"http://127.0.0.1:{self.server_address[1]}"
        return {"proxy": {"server": server, "bypass": HERE}}

    def taken(self) -> list[str]:
        """What was asked for since, each address once, and forgotten."""
        found, self.asked = list(dict.fromkeys(self.asked)), []
        return found

    def fail_for_what_was_asked(self) -> None:
        if found := self.taken():
            pytest.fail(
                f"a page asked for {', '.join(found)}: it must stay on this machine",
                pytrace=False,
            )
