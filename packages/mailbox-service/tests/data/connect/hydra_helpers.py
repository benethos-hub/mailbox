"""Hydra's admin API mocked for the tests of the module behind the seam:
what it was asked, and what it answers."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import parse_qs

import httpx

from benethos_mailbox_service.data.connect import HydraAuthorizationServer
from benethos_mailbox_service.data.protocols import BesideClient

ADMIN = "http://127.0.0.1:4445"

Handler = Callable[[httpx.Request], httpx.Response]


class Admin:
    """The admin API: what it was asked, and what it answers."""

    def __init__(self, answer: Handler) -> None:
        self.asked: list[httpx.Request] = []
        self._answer = answer

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return self._answer(request)

    @property
    def last(self) -> httpx.Request:
        return self.asked[-1]


def server_for(answer: Handler) -> tuple[HydraAuthorizationServer, Admin]:
    admin = Admin(answer)
    client = BesideClient(transport=httpx.MockTransport(admin))
    return HydraAuthorizationServer(ADMIN + "/", client), admin


def query(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}
