"""A folder's messages through Graph, newest first, and the search
results under their immutable ids."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from benethos_mailbox_common.values import secret

from ....common import opaque
from ...models import OUTSIDE_ALL, MessageFilter, MessageSummary, Page
from ...protocols import path_part
from .. import rules
from . import mappers
from .api import Graph, own_path
from .shapes import Batch, Listing
from .shapes import Message as GraphMessage

# The most messages Graph puts on one page.
MOST = 1000
# What the prefix of a cursor names: a place in a list of this provider.
_CURSOR = "m_"
_SECOND = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True, slots=True)
class _Place:
    """Where a list stands: down to the second ``second``, and the marks
    of the messages of that second it gave already. Graph's own next page
    counts from the top instead: a message gone from there since would
    pass one over, a new one repeat one."""

    second: datetime
    given: tuple[str, ...]

    @property
    def before(self) -> datetime:
        """Every message of the second lies before it: Graph writes the
        time to the second, and compares what it cut off as well."""
        return self.second + timedelta(seconds=1)

    def cursor(self, scope: str) -> str:
        parts = [scope, rules.utc_stamp(self.second), list(self.given)]
        return opaque.encode(_CURSOR, parts)


def _mark(message_id: str) -> str:
    """A short stand-in for a message's id among those given."""
    return secret.digest(message_id)[:16]


def _place(cursor: str, scope: str) -> _Place:
    """The place a cursor of this list names. Another list's, one made up
    and one from before (a next page of Graph's) is refused."""
    parts = opaque.fields(_CURSOR, cursor, str, str, list)
    if parts is None or parts[0] != scope:
        raise rules.invalid_cursor()
    try:
        place = _Place(
            datetime.strptime(parts[1], _SECOND).replace(tzinfo=UTC),
            tuple(str(mark) for mark in parts[2]),
        )
        rules.utc_stamp(place.before)
    except (ValueError, OverflowError):
        raise rules.invalid_cursor() from None
    return place


def _after(place: _Place | None, found: list[GraphMessage]) -> _Place | None:
    """The place after ``found``, whose last message is the oldest. A
    message without a time counts to the ones it stands among."""
    times = [m.received_date_time for m in found if m.received_date_time]
    if not times:
        return place
    second = times[-1].astimezone(UTC).replace(microsecond=0)
    given = [
        _mark(m.id)
        for m in found
        if m.received_date_time is None
        or m.received_date_time.astimezone(UTC).replace(microsecond=0) == second
    ]
    kept = place.given if place is not None and place.second == second else ()
    return _Place(second, (*kept, *given))


async def list_messages(
    graph: Graph,
    folder_id: str,
    limit: int,
    cursor: str | None,
    search: MessageFilter | None,
) -> Page[MessageSummary]:
    """The folder ``all`` is every folder but the trash and junk."""
    # A cursor is bound to the folder and the search it was given for.
    scope = rules.cursor_scope(folder_id, search)
    path = (
        "/me/messages"
        if folder_id == rules.ALL
        else f"/me/mailFolders/{path_part(folder_id)}/messages"
    )
    query, rest = mappers.query(search)
    if "$search" in query:
        found, following = await _searched(graph, path, query, limit, cursor, scope)
    else:
        found, following = await _listed(graph, path, search, limit, cursor, scope)
    items = [mappers.summary(item) for item in found]
    if folder_id != rules.ALL:
        # A cursor of a search carries a path of Graph's: only what lies
        # in the folder asked for counts, whatever that path lists.
        items = [i for i in items if folder_id in i.folder_ids]
    if folder_id == rules.ALL:
        # Graph lists every folder: the trash and junk leave after
        # each page, so a page can come back short.
        outside = await _outside_all(graph)
        items = [i for i in items if not outside.intersection(i.folder_ids)]
    return Page[MessageSummary](
        items=[item for item in items if mappers.keeps(item, rest)],
        next_cursor=following,
    )


async def _listed(
    graph: Graph,
    path: str,
    search: MessageFilter | None,
    limit: int,
    cursor: str | None,
    scope: str,
) -> tuple[list[GraphMessage], str | None]:
    """A page by what the one before gave last, and the cursor after it.
    Asked for as many more as the last second gave already, which Graph
    answers once more."""
    place = _place(cursor, scope) if cursor else None
    given = frozenset(place.given) if place else frozenset()
    query, _ = mappers.query(search, place.before if place else None)
    params = {
        **mappers.SUMMARY_PARAMS,
        "$top": str(min(limit + len(given), MOST)),
        **query,
    }
    first = await graph.read(Listing[GraphMessage], "GET", path, params=params)
    found: list[GraphMessage] = []
    more = False
    async for page in graph.pages(first):
        found = [item for item in page.value if _mark(item.id) not in given]
        more = page.next_link is not None
        if found:
            break
    after = _after(place, found[:limit])
    if after is None or not (more or len(found) > limit):
        return found[:limit], None
    return found[:limit], after.cursor(scope)


async def _searched(
    graph: Graph,
    path: str,
    query: dict[str, str],
    limit: int,
    cursor: str | None,
    scope: str,
) -> tuple[list[GraphMessage], str | None]:
    """A page of a search with text, and the cursor of the next: Graph's
    own next page, as it takes no filter by time beside the text."""
    if cursor:
        after = own_path(rules.cursor_value(_CURSOR, cursor, scope))
        body = await graph.read(Listing[GraphMessage], "GET", after)
    else:
        params = {**mappers.SUMMARY_PARAMS, "$top": str(limit), **query}
        body = await graph.read(Listing[GraphMessage], "GET", path, params=params)
    link = body.next_link
    return (
        await _immutable(graph, body.value),
        rules.bound_cursor(_CURSOR, scope, own_path(link)) if link else None,
    )


async def _outside_all(graph: Graph) -> set[str]:
    """The folders ``all`` leaves out: the trash and junk."""
    roles = await graph.folder_roles()
    return {f for f, role in roles.items() if role in OUTSIDE_ALL}


async def _immutable(graph: Graph, items: list[GraphMessage]) -> list[GraphMessage]:
    """Search results under their immutable ids.

    Seen live: Graph's search ignores the preference for immutable ids,
    a message fetched by such an id comes back under it again, and
    ``translateExchangeIds`` is refused for personal accounts. A list
    filtered by ``internetMessageId`` does answer with immutable ids:
    so each result is looked up by its Message-ID, twenty to a JSON
    batch, in the folder it was found in. One that cannot be looked
    up keeps the id the search gave.
    """
    ids: dict[str, str] = {}
    wanted = [item for item in items if item.internet_message_id]
    urls = []
    for item in wanted:
        header = (item.internet_message_id or "").replace("'", "''")
        query = urlencode(
            {
                "$select": "id,parentFolderId",
                "$filter": f"internetMessageId eq '{header}'",
            }
        )
        urls.append(f"/me/messages?{query}")
    found = await graph.batch(urls, Batch[Listing[GraphMessage]])
    for n, body in found.items():
        item = wanted[n]
        same = [f for f in body.value if f.parent_folder_id == item.parent_folder_id]
        if len(same) == 1:
            ids[item.id] = same[0].id
    return [item.model_copy(update={"id": ids.get(item.id, item.id)}) for item in items]
