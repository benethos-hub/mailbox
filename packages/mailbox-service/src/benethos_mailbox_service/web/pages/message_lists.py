"""The list a message was opened from: a folder of an account or Mail
search. Its value travels as ``list`` with the message's page and its
forms, so the page walks Newer and Older of that list and an action
comes back to it (docs/mailbox-service/ui/pages.md 4.4)."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import parse_qsl, urlencode

from fastapi import Request
from pydantic import ValidationError

from ...data.models import Folder, FolderRole, MessageFilter
from ...domain.mailbox import MailboxService, find_folder
from ...domain.rights import Access
from ...errors import MailboxServiceError
from ..search import FIELDS, FLAGS, filter_from
from .forms import first_problem
from .navigation import SEARCHED, list_url, message_url
from .refusals import sentence
from .templates import PAGE_SIZE

# What of a message list's query its message pages carry: the search and
# the cursor of its page. A folder goes along by its id, Mail search by
# its folder role and its accounts.
_LIST_KEYS = frozenset((*FIELDS, *FLAGS, "cursor"))
_SEARCH_KEYS = _LIST_KEYS | {"folder", "account"}


def search_in(
    query: Mapping[str, str],
) -> tuple[MessageFilter | None, dict[str, str], str]:
    """The filter a query asks for, the fields to fill the form with again,
    and what was wrong with it."""
    fields = {k: query[k].strip() for k in (*FIELDS, *FLAGS) if k in query}
    fields = {k: v for k, v in fields.items() if v}
    try:
        return filter_from(fields), fields, ""
    except ValidationError as exc:
        return None, fields, sentence(first_problem(exc))


def folder_list(request: Request, folder_id: str) -> str:
    """The list of a folder a message is opened from, as ``list``."""
    query = [(k, v) for k, v in request.query_params.items() if k in _LIST_KEYS]
    return urlencode([("folder", folder_id), *query])


def search_list(request: Request) -> str:
    """The list of Mail search a message is opened from, as ``list``."""
    query = [(k, v) for k, v in request.query_params.multi_items() if k in _SEARCH_KEYS]
    return urlencode([*parse_qsl(SEARCHED), *query])


def from_search(listed: str) -> bool:
    """Whether ``listed`` is a list of Mail search."""
    return listed.startswith(SEARCHED)


async def neighbours(
    caller: Access,
    account_id: str,
    mailbox: MailboxService,
    folders: list[Folder],
    message_id: str,
    listed: str,
) -> tuple[str | None, str | None]:
    """The newer and the older message of the list ``listed``, read again
    with one call of the list. At the end of its page the older is the
    list's next page. Neither without a list, or when the message is no
    longer on it."""
    if not listed:
        return None, None
    query = parse_qsl(listed)
    search, _, problem = search_in(dict(query))
    if problem:
        return None, None
    try:
        if from_search(listed):
            found = await _searched(caller, mailbox, query, search)
        else:
            found = await _in_folder(
                caller, account_id, mailbox, folders, query, search
            )
    except MailboxServiceError:
        return None, None
    if found is None:
        return None, None
    keys, more = found
    if (account_id, message_id) not in keys:
        return None, None
    at = keys.index((account_id, message_id))

    def opened(key: tuple[str, str]) -> str:
        return message_url(*key, listed)

    newer = opened(keys[at - 1]) if at > 0 else None
    older = opened(keys[at + 1]) if at + 1 < len(keys) else None
    if older is None and more:
        rest = [(k, v) for k, v in query if k != "cursor"]
        older = list_url(account_id, urlencode([*rest, ("cursor", more)]))
    return newer, older


_Found = tuple[list[tuple[str, str]], str | None]


async def _in_folder(
    caller: Access,
    account_id: str,
    mailbox: MailboxService,
    folders: list[Folder],
    query: list[tuple[str, str]],
    search: MessageFilter | None,
) -> _Found | None:
    asked = dict(query)
    current = find_folder(folders, asked.get("folder", ""))
    if current is None:
        return None
    page = await mailbox.list_messages(
        caller,
        account_id,
        folder_id=current.id,
        search=search,
        limit=PAGE_SIZE,
        cursor=asked.get("cursor"),
    )
    return [(account_id, m.id) for m in page.items], page.next_cursor


async def _searched(
    caller: Access,
    mailbox: MailboxService,
    query: list[tuple[str, str]],
    search: MessageFilter | None,
) -> _Found | None:
    asked = dict(query)
    try:
        role = FolderRole(asked.get("folder") or FolderRole.INBOX.value)
    except ValueError:
        return None
    page = await mailbox.list_all_messages(
        caller,
        account_ids=[v for k, v in query if k == "account"] or None,
        folder_role=role,
        search=search,
        limit=PAGE_SIZE,
        cursor=asked.get("cursor"),
    )
    # Every message of Mail search names its account.
    keys = [(m.account_id, m.id) for m in page.items if m.account_id]
    return keys, page.next_cursor
