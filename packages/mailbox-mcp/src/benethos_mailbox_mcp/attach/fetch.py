"""A file to attach fetched below an address of
``MAILBOX_MCP_ATTACH_URLS``."""

from __future__ import annotations

import logging
import time

import anyio
import httpx

from benethos_mailbox_common.values import urls

from ..errors import ToolError
from ..settings import variable
from .refusals import listed, refused, too_large, within

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.sources")

# One fetch, connecting and reading together.
FETCH_SECONDS = 30
_REDIRECTS = range(300, 400)
_SERVER_ERRORS = range(500, 600)


async def fetched(
    source: str,
    filename: str,
    addresses: tuple[urls.FetchAddress, ...],
    transport: httpx.AsyncBaseTransport | None,
    left: int,
) -> bytes:
    """The file at the URL ``source``, held to the ``addresses`` allowed
    before anything is asked, fetched through ``transport``."""
    if not addresses:
        raise refused(
            filename,
            f"this server fetches no URL ({variable('attach_urls')} is not set)."
            " Give its content as data instead.",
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
            "the URL lies under none of the addresses this server fetches from:"
            f" {listed(addresses)}. Another one goes into"
            f" {variable('attach_urls')}. Nothing was requested.",
            "a URL outside the addresses",
        )
    began = time.monotonic()
    try:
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
    if length.isdigit():
        within(int(length), filename, left)
    data = bytearray()
    # It decodes nothing: an encoding other than identity was refused.
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > left:
            raise too_large(filename, len(data), left)
    within(len(data), filename, left)
    return bytes(data)
