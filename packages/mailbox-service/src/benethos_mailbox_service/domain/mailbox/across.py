"""Messages of several accounts in one list, merged newest first.

Each account is read in windows of its own pages. Where each account
stands is kept between two pages (``places``), the cursor names it.
Accounts the caller may not read
are left out without a word, like in ``list_accounts``. An account that
fails leaves the page incomplete, it does not fail the request. So does
one without the folder of the role asked for, on the first page.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ...common.clock import utc_now
from ...data.models import (
    AccountFailure,
    FolderRole,
    MessageFilter,
    MessagePage,
    MessageSummary,
    Page,
)
from ...errors import NotSupportedError
from ..accounts import for_list
from ..rights import Access
from . import merge
from .calls import Calls
from .fingerprint import fingerprint
from .places import Places
from .reach import Reach, reach_of

OPERATION = "list_all_messages"

# The pages of one account read for one page of the list. A grant that
# reaches little of the folder would read the whole account at once:
# the next page of the list reads on from there.
PAGES = 10


class AcrossAccounts:
    def __init__(self, calls: Calls, clock: Callable[[], datetime] = utc_now) -> None:
        self._calls = calls
        self._places = Places(clock)

    async def list_all_messages(
        self,
        access: Access,
        *,
        account_ids: list[str] | None,
        folder_role: FolderRole | None,
        search: MessageFilter | None = None,
        limit: int,
        cursor: str | None,
    ) -> MessagePage:
        failures: list[AccountFailure] = []
        allowed = access.among(OPERATION, self._calls.ids(), account_ids)
        visible, reaches = await self._visible(access, allowed, failures)
        folder_role = folder_role or FolderRole.INBOX
        query = fingerprint(folder_role, search)
        if cursor is not None:
            carried = merge.read(self._places.at(access.user_id, cursor), query)
            positions = {a: p for a, p in carried.at.items() if a in allowed}
            size = carried.size
        else:
            positions = {a: merge.Position("", None) for a in allowed}
            size = limit
        await self._place(positions, visible, folder_role, failures, reaches)
        window = merge.Window(size, limit)
        chunks = await merge.per_account(
            [
                a
                for a, p in positions.items()
                if p.folder_id and not p.done and a in visible
            ],
            lambda a: self._window(a, positions[a], search, window, reaches.get(a)),
            failures,
        )
        # An account that failed is named in ``failures`` and keeps its place
        # while others deliver, to join again later, also when it could not
        # name its folders. Once every account
        # still open has failed, the list ends: a cursor that promises more
        # from accounts that do not answer would promise it forever.
        if not chunks:
            positions = {
                a: merge.Position(p.folder_id, None, done=True)
                for a, p in positions.items()
            }
        items = await self._merged(chunks, positions, limit)
        more = any(not p.done for p in positions.values())
        place = merge.written(merge.Positions(positions, size), query)
        return MessagePage(
            items=items,
            next_cursor=self._places.keep(access.user_id, place) if more else None,
            incomplete=failures,
        )

    async def _visible(
        self,
        access: Access,
        visible: list[str],
        failures: list[AccountFailure],
    ) -> tuple[list[str], dict[str, Reach | None]]:
        """Of the accounts the caller may list those that answer, and the
        reach of those whose grants name folders. An account whose folders
        cannot be read now fails like any other."""
        narrowed = [a for a in visible if access.folder_scopes(OPERATION, a)]
        reaches = await merge.per_account(
            narrowed,
            lambda a: reach_of(self._calls, access, OPERATION, a),
            failures,
        )
        return [a for a in visible if a not in narrowed or a in reaches], reaches

    async def _place(
        self,
        positions: dict[str, merge.Position],
        visible: list[str],
        role: FolderRole,
        failures: list[AccountFailure],
        reaches: dict[str, Reach | None],
    ) -> None:
        """The folder of the role for each account that has no place yet:
        all of them on the first page, later one that could not answer
        then. One without such a folder, or out of reach, leaves."""
        waiting = [a for a in visible if a in positions and not positions[a].folder_id]
        folders = await merge.per_account(
            waiting,
            lambda a: self._calls.call(a, lambda p: p.list_folders()),
            failures,
        )
        # In the order asked for, whichever answered first.
        for account_id in waiting:
            if (found := folders.get(account_id)) is None:
                continue
            match = next((f for f in found if f.role is role), None)
            reach = reaches.get(account_id)
            if match is None:
                # Named once: its messages never come.
                del positions[account_id]
                missing = NotSupportedError(f"the account has no {role.value} folder")
                failures.append(
                    AccountFailure(
                        account_id=account_id,
                        code=missing.code,
                        message=missing.message,
                    )
                )
            elif reach is None or match.id in reach.ids or role is FolderRole.ALL:
                positions[account_id] = merge.Position(match.id, None)
            else:
                del positions[account_id]

    async def _window(
        self,
        account_id: str,
        position: merge.Position,
        search: MessageFilter | None,
        window: merge.Window,
        reach: Reach | None = None,
    ) -> list[merge.Chunk]:
        """At least ``window.limit`` of the account's next messages, or all
        it has left, or what ``PAGES`` pages hold: the merge stops where
        such a window runs out, so that it cannot skip a newer one. Read
        in pages of ``window.size`` always, so the page begun is the same
        one, whatever the limit of each page of the list. Out of ``reach`` left
        out: the same each time a page is read. An account that cannot
        search fails, and is named in ``incomplete``."""
        await self._calls.require(account_id, for_list(search))

        async def page(cursor: str | None) -> Page[MessageSummary]:
            found = await self._calls.call(
                account_id,
                lambda p: p.list_messages(
                    position.folder_id,
                    limit=window.size,
                    cursor=cursor,
                    search=search,
                ),
            )
            return found if reach is None else in_reach(found, reach)

        first = await page(position.cursor)
        chunks = [
            merge.left_of(
                position.cursor, first.items, first.next_cursor, position.given
            )
        ]
        while (
            chunks[-1].next_cursor
            and len(chunks) < PAGES
            and sum(len(c.items) for c in chunks) < window.limit
        ):
            cursor = chunks[-1].next_cursor
            more = await page(cursor)
            chunks.append(merge.left_of(cursor, more.items, more.next_cursor))
        return chunks

    async def _merged(
        self,
        chunks: dict[str, list[merge.Chunk]],
        positions: dict[str, merge.Position],
        limit: int,
    ) -> list[MessageSummary]:
        """The newest ``limit`` of the windows, under our ids. Each
        account's position moves past what it gave."""
        taken = merge.newest_of(chunks, limit)
        published: dict[str, list[MessageSummary]] = {}
        for account_id, window in chunks.items():
            mine = [item for item, owner in taken if owner == account_id]
            positions[account_id] = merge.advance(
                positions[account_id], window, len(mine)
            )
            # Only what is handed out gets our ids.
            published[account_id] = await self._calls.published(
                account_id, mine, listed=True
            )
        return [published[owner].pop(0) for _, owner in taken]


def in_reach(page: Page[MessageSummary], reach: Reach) -> Page[MessageSummary]:
    """The page without the messages out of reach."""
    return Page[MessageSummary](
        items=[item for item in page.items if reach.sees(item.folder_ids)],
        next_cursor=page.next_cursor,
    )
