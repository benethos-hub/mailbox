"""A file to attach fetched below an address of
``MAILBOX_MCP_ATTACH_URLS``, or of a caller's, and how many are fetched
at once."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

import anyio
import httpx

from benethos_mailbox_common.values import urls

from ..errors import ToolError
from ..settings import variable
from .refusals import listed, refused, too_large, within

logger = logging.getLogger(__name__)

# One fetch, connecting and reading together.
FETCH_SECONDS = 30
_REDIRECTS = range(300, 400)
_SERVER_ERRORS = range(500, 600)


class Fetches:
    """How many files a server fetches at once: at most ``at_once`` for
    every caller together, and ``per_caller`` for one caller where it is
    set. Counted in memory, each place given back when its fetch ends,
    whichever way. A fetch beyond either is refused at once."""

    def __init__(self, at_once: int, per_caller: int | None = None) -> None:
        self.at_once = at_once
        self.per_caller = per_caller
        self._all = 0
        self._by: dict[str, int] = {}

    @contextmanager
    def taken(self, filename: str, caller: str | None) -> Iterator[None]:
        """A place for the fetch of ``filename`` for ``caller``, held
        inside."""
        mine = self._by.get(caller, 0) if caller is not None else 0
        if self._all >= self.at_once:
            raise refused(
                filename,
                "as many files as this server fetches at once"
                f" ({self.at_once}) are fetched now. Try again shortly.",
                "the cap on fetches at once",
            )
        if caller is not None and self.per_caller is not None:
            if mine >= self.per_caller:
                raise refused(
                    filename,
                    "as many files as are fetched for you at once"
                    f" ({self.per_caller}) are fetched now. Try again shortly.",
                    "the cap on fetches for one caller",
                )
        self._all += 1
        if caller is not None:
            self._by[caller] = mine + 1
        try:
            yield
        finally:
            self._all -= 1
            if caller is not None:
                left = self._by[caller] - 1
                if left:
                    self._by[caller] = left
                else:
                    del self._by[caller]


async def fetched(
    source: str,
    filename: str,
    addresses: tuple[urls.FetchAddress, ...],
    transport: httpx.AsyncBaseTransport | None,
    left: int,
    *,
    fetches: Fetches | None = None,
    caller: str | None = None,
) -> bytes:
    """The file at the URL ``source``, held to the ``addresses`` allowed
    before anything is asked, fetched through ``transport``, within the
    places of ``fetches`` for ``caller``."""
    if not addresses:
        raise refused(
            filename,
            (
                "no address to fetch a file from is allowed for you. An"
                " administrator of the mail service adds one."
                if caller is not None
                else f"this server fetches no URL ({variable('attach_urls')}"
                " is not set)."
            )
            + " Give its content as data instead.",
            "a URL was given, no address is set",
        )
    try:
        wanted = urls.fetch_address(source, query=True)
    except ValueError:
        wanted = None
    if wanted is None or not any(a.covers(wanted) for a in addresses):
        logger.info("a file to attach was not fetched: not under an allowed address")
        raise refused(
            filename,
            (
                "the URL lies under none of the addresses allowed for you:"
                f" {listed(addresses)}. An administrator of the mail service"
                " adds another one."
                if caller is not None
                else "the URL lies under none of the addresses this server"
                f" fetches from: {listed(addresses)}. Another one goes into"
                f" {variable('attach_urls')}."
            )
            + " Nothing was requested.",
            "a URL outside the addresses",
        )
    began = time.monotonic()
    try:
        if fetches is None:
            data = await _download(source, filename, wanted, transport, left)
        else:
            with fetches.taken(filename, caller):
                data = await _download(source, filename, wanted, transport, left)
    except ToolError as exc:
        logger.info(
            "a file to attach was not fetched over %s from %s: %s",
            wanted.scheme,
            wanted.host,
            exc.kind,
        )
        raise
    logger.info(
        "fetched a file to attach over %s from %s: %d bytes in %d ms",
        wanted.scheme,
        wanted.host,
        len(data),
        (time.monotonic() - began) * 1000,
    )
    return data


async def _download(
    source: str,
    filename: str,
    wanted: urls.FetchAddress,
    transport: httpx.AsyncBaseTransport | None,
    left: int,
) -> bytes:
    """The body of a GET of ``source``: no token, no redirect followed,
    no proxy for this machine, nothing compressed, at most ``left``
    bytes, and all of it within ``FETCH_SECONDS``."""
    try:
        with anyio.fail_after(FETCH_SECONDS):
            async with (
                httpx.AsyncClient(
                    transport=transport,
                    follow_redirects=False,
                    timeout=FETCH_SECONDS,
                    trust_env=wanted.host not in urls.LOOPBACK,
                    headers={"Accept-Encoding": "identity"},
                ) as http,
                http.stream("GET", source) as response,
            ):
                return await _body(response, filename, wanted.host, left)
    except (TimeoutError, httpx.TransportError):
        raise refused(
            filename,
            f"{wanted.host} could not be reached or did not answer in time. Try"
            " again, or give its content as data.",
            "the host could not be reached",
        ) from None
    except httpx.InvalidURL:
        # What the check of the address lets through and httpx does not.
        raise refused(
            filename, "it is no URL that can be asked.", "a URL httpx refuses"
        ) from None


async def _body(response: httpx.Response, filename: str, host: str, left: int) -> bytes:
    """The body of a ``response`` of 200, unchanged, checked before and
    while it is read. Nothing of another answer reaches the model."""
    status = response.status_code
    if status != httpx.codes.OK:
        said = f"{host} answered {status}."
        if status in _REDIRECTS:
            said += " No redirect is followed."
        elif status in _SERVER_ERRORS:
            said += " Try again later."
        else:
            said += " A link that ran out answers so."
        raise refused(filename, said, f"the URL answered {status}")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise refused(
            filename, "the answer came compressed, which is not taken.", "compressed"
        )
    length = response.headers.get("content-length", "")
    if length.isascii() and length.isdigit():
        within(int(length), filename, left)
    data = bytearray()
    # It decodes nothing: an encoding other than identity was refused.
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > left:
            raise too_large(filename, len(data), left)
    within(len(data), filename, left)
    return bytes(data)
