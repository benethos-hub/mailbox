"""Microsoft Graph on the wire, for one account: each request with its
access token and the preference for immutable ids, a refused token
renewed once, a change Exchange calls a conflict tried again, Graph's
pages followed, JSON batches, the well-known folders, and Graph's errors
as this project's."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from typing import Any, TypeVar
from urllib.parse import urlsplit

import anyio
from pydantic import BaseModel

from ....common.chunks import batched
from ....common.ratelimit import backoff
from ....errors import (
    ChangesExpiredError,
    MailboxServiceError,
    NotFoundError,
    ProviderError,
)
from ...models import FolderRole
from ...protocols import (
    Answer,
    ApiClient,
    of_a_send,
    refuse_dot_segments,
    refused,
    standard_refusals,
    wire,
)
from .. import rules
from ..base import TokenSource
from ..tokenapi import TokenApi, signed
from . import mappers
from .shapes import Batch, ErrorDetail, Failure, Item, Listing, Placed

# DEBUG alone: the data layer decides nothing (docs/mailbox-service/LOGGING.md rule
# 6.2). A pause Graph asks for reaches the domain as an error.
log = logging.getLogger(__name__)

GRAPH = "https://graph.microsoft.com"
VERSION = "/v1.0"
# A page of folders or of message ids, as many as Graph hands out at once.
PAGE_SIZE = 250
# Requests in one JSON batch, Graph's limit.
BATCH_SIZE = 20
# Requests of a batch Graph put off (429) are asked again this often at
# most, after the wait it names or a growing pause, and not at all when it
# asks for more than BATCH_WAIT seconds: a caller waits for the answer.
BATCH_TRIES = 3
BATCH_PAUSE = 1.0
BATCH_WAIT = 10.0
# The bytes of one PUT to an upload session: a multiple of 320 KiB, below
# the 4 MB Graph takes per request.
UPLOAD_RANGE = 10 * 320 * 1024
# Ids that survive a move (CONCEPT 4.1), asked for on every request.
IMMUTABLE_IDS = 'IdType="ImmutableId"'
# Exchange refuses a change of an item that changed a moment before, such
# as a mark set right after another (seen live): tried again this often,
# after a growing pause from this one.
CONFLICT = "ErrorIrresolvableConflict"
CONFLICT_TRIES = 3
CONFLICT_PAUSE = 1.0

S = TypeVar("S", bound=BaseModel)
T = TypeVar("T")
L = TypeVar("L", bound=Listing[Any])


class Graph(TokenApi):
    who = "microsoft"

    def __init__(
        self,
        tokens: TokenSource,
        http: ApiClient | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        super().__init__(tokens, http, clock, sleep)
        self._roles: dict[str, FolderRole] | None = None
        self._root: str | None = None

    async def call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
        content_type: str | None = None,
        prefer: str | None = None,
        sends: bool = False,
    ) -> Answer:
        """One Graph request. ``path`` below ``/v1.0``, e.g. ``/me/messages``.
        While Graph asked to be left alone, nothing is sent. A change
        Exchange refuses as a conflict goes again after a pause.
        ``prefer``: a preference beside the one for immutable ids.
        ``sends``: the request sends a mail (``of_a_send``)."""
        self._rested("microsoft")
        tries = CONFLICT_TRIES if method == "PATCH" else 1
        for attempt in range(tries):
            if attempt:
                await self._sleep(backoff(attempt - 1, base=CONFLICT_PAUSE))
            answer = await self._signed(
                method, path, params, json_body, content, content_type, prefer
            )
            if answer.ok or _code(answer) != CONFLICT:
                break
            log.debug("microsoft answered a conflict on attempt %d", attempt + 1)
        if not answer.ok:
            rest = answer.retry_after if answer.status in (429, 503) else 0.0
            self._rest(rest)
            if rest > 0:
                log.debug("microsoft asked to wait %.0fs", rest)
            failure = _failure(answer)
            raise of_a_send(answer, failure) if sends else failure
        return answer

    async def _signed(
        self,
        method: str,
        path: str,
        params: Mapping[str, str] | None,
        json_body: Any,
        content: bytes | None,
        content_type: str | None,
        prefer: str | None,
    ) -> Answer:
        """One request with the access token and the preference for
        immutable ids, the token renewed once where Graph refuses it."""
        preferred = f"{IMMUTABLE_IDS}, {prefer}" if prefer else IMMUTABLE_IDS

        def send(token: str) -> Awaitable[Answer]:
            headers = {"Authorization": f"Bearer {token}", "Prefer": preferred}
            if content_type:
                headers["Content-Type"] = content_type
            return self._http.request(
                method,
                f"{GRAPH}{VERSION}{path}",
                headers=headers,
                params=params,
                json_body=json_body,
                content=content,
            )

        return await signed(self.tokens, send)

    async def pages(self, first: L) -> AsyncIterator[L]:
        """``first`` and every page after it, as Graph links them."""
        page = first
        while True:
            yield page
            if not page.next_link:
                return
            page = await self.read(type(page), "GET", own_path(page.next_link))

    async def all(
        self, listing: type[Listing[T]], path: str, params: Mapping[str, str]
    ) -> list[T]:
        """Every item of a list, following Graph's pages. ``listing``
        names what the items are, e.g. ``Listing[MailFolder]``."""
        items: list[T] = []
        first = await self.read(listing, "GET", path, params=params)
        async for page in self.pages(first):
            items.extend(page.value)
        return items

    async def batch(self, urls: list[str], batch: type[Batch[T]]) -> dict[int, T]:
        """GET each of ``urls`` under immutable ids, twenty to a JSON
        batch. The body of each answered with 200, by its index.
        ``batch`` names what the bodies are, e.g. ``Batch[Message]``. Each
        URL passes the check of a path any single request passes: inside
        the body of ``$batch`` no other check sees it. Graph throttles the
        requests of a batch one by one: those it puts off are asked again,
        and where it keeps putting them off, the whole ends as a request
        put off does, for a missing body would read as nothing there."""
        for url in urls:
            refuse_dot_segments(f"{GRAPH}{VERSION}{url}")
        bodies: dict[int, T] = {}
        later: list[tuple[int, str]] = []
        rest = 0.0
        for chunk in batched(list(enumerate(urls)), BATCH_SIZE):
            put_off, wait = await self._batched(chunk, batch, bodies)
            later += put_off
            rest = max(rest, wait)
        for attempt in range(BATCH_TRIES - 1):
            if not later or rest > BATCH_WAIT:
                break
            await self._sleep(rest or backoff(attempt, base=BATCH_PAUSE))
            log.debug("microsoft put off %d requests of a batch", len(later))
            again, later, rest = later, [], 0.0
            # One after the other: a mailbox takes few at the same time.
            for one in again:
                put_off, wait = await self._batched([one], batch, bodies)
                later += put_off
                rest = max(rest, wait)
        if later:
            self._rest(rest)
            raise rules.resting("microsoft asked to wait", rest or BATCH_PAUSE)
        return bodies

    async def _batched(
        self,
        chunk: Sequence[tuple[int, str]],
        batch: type[Batch[T]],
        bodies: dict[int, T],
    ) -> tuple[list[tuple[int, str]], float]:
        """One JSON batch, its bodies into ``bodies``. Answers the requests
        Graph put off, and the longest wait it asked for."""
        requests = [
            {
                "id": str(n),
                "method": "GET",
                "url": url,
                "headers": {"Prefer": IMMUTABLE_IDS},
            }
            for n, url in chunk
        ]
        answer = await self.read(
            batch, "POST", "/$batch", json_body={"requests": requests}
        )
        asked = {str(n): (n, url) for n, url in chunk}
        put_off: list[tuple[int, str]] = []
        rest = 0.0
        for reply in answer.responses:
            if reply.id not in asked:
                raise ProviderError(
                    "microsoft answered a request of a batch nobody made"
                )
            if reply.status == 429:
                put_off.append(asked[reply.id])
                headers = {k.lower(): v for k, v in (reply.headers or {}).items()}
                rest = max(rest, Answer(429, b"", headers).retry_after)
            elif reply.status == 200 and reply.body is not None:
                bodies[asked[reply.id][0]] = reply.body
        return put_off, rest

    async def upload(self, url: str, data: bytes) -> None:
        """A file in ranges, in order, to an upload session's own URL. It
        carries its authorization, so no token goes with it. The URL is
        never logged or named in an error."""
        total = len(data)
        for start in range(0, total, UPLOAD_RANGE):
            part = data[start : start + UPLOAD_RANGE]
            end = start + len(part) - 1
            answer = await self._http.request(
                "PUT",
                url,
                headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Range": f"bytes {start}-{end}/{total}",
                },
                content=part,
            )
            if not answer.ok:
                raise _failure(answer)

    async def move(self, shape: type[S], path: str, destination: str) -> S:
        """Moves the folder or message at ``path``. Graph answers with it
        in its new place."""
        return await self.read(
            shape, "POST", f"{path}/move", json_body={"destinationId": destination}
        )

    async def placed(self, path: str) -> Placed:
        """Where the message at ``path`` is, and whether it is a draft."""
        return await self.read(
            Placed, "GET", path, params={"$select": "parentFolderId,isDraft"}
        )

    async def folder_roles(self) -> dict[str, FolderRole]:
        """The id of each well-known folder the mailbox has, and its role."""
        if self._roles is None:
            roles: dict[str, FolderRole] = {}
            for name, role in mappers.WELL_KNOWN.items():
                try:
                    found = await self.read(
                        Item, "GET", f"/me/mailFolders/{name}", params={"$select": "id"}
                    )
                except NotFoundError:
                    continue
                roles[found.id] = role
            self._roles = roles
        return self._roles

    async def role_id(self, role: FolderRole) -> str:
        for folder_id, found in (await self.folder_roles()).items():
            if found is role:
                return folder_id
        raise rules.no_folder(role)

    async def root_id(self) -> str:
        """The mailbox's root folder, which Graph names as the parent of a
        top-level folder."""
        if self._root is None:
            item = await self.read(Item, "GET", "/me/mailFolders/msgfolderroot")
            self._root = item.id
        return self._root

    def forget(self) -> None:
        """The folders read again: after a new sign-in they may differ."""
        self._roles = None


def own_path(link: str) -> str:
    """The path of a Graph link, e.g. a next page, below ``/v1.0``. Refuses
    any other host: a cursor comes back from the caller, and a forged one
    must not carry the token elsewhere. A host ``urlsplit`` cannot read
    is no cursor of ours."""
    try:
        parts = urlsplit(link)
    except ValueError:
        raise rules.invalid_cursor() from None
    if (parts.scheme or parts.netloc) and f"{parts.scheme}://{parts.netloc}" != GRAPH:
        raise rules.invalid_cursor()
    # A full link names the version, but a cursor handed out before does not.
    rest = parts.path.removeprefix(VERSION) if parts.netloc else parts.path
    if not rest.startswith("/me/") or ".." in rest:
        raise rules.invalid_cursor()
    return f"{rest}?{parts.query}" if parts.query else rest


def _code(answer: Answer) -> str | None:
    """Graph's code of a refused request, such as ``ErrorItemNotFound``."""
    found = wire.read(Failure, answer.body)
    return found.error.code if found and found.error else None


def _failure(answer: Answer) -> MailboxServiceError:
    """Graph's error as this project's, with Graph's code and message."""
    found = wire.read(Failure, answer.body)
    error = (found.error if found else None) or ErrorDetail()
    code = error.code or answer.status
    text = f"microsoft: {error.message or 'request failed'} ({code})"
    return refused(
        answer,
        "microsoft",
        text,
        {
            **standard_refusals("microsoft refused the access token: sign in again"),
            # A delta token Graph no longer keeps.
            410: ChangesExpiredError,
        },
        code,
    )
