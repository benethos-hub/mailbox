"""Reading mail: every account's inbox together, one account's folders and
messages or conversations, a conversation, a message with the others of
its conversation, its attachments and its original.

Mail is foreign content. A body is shown as text, escaped like everything
else. An HTML-only mail shows as the text made from its HTML, never as
HTML. An attachment or the original is only ever downloaded, never shown
on this origin.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import ValidationError

from benethos_mailbox_common.mail import plaintext

from ....common.urls import path_and_query
from ....data.models import (
    Folder,
    FolderRole,
    Message,
    MessageFilter,
    MessageSummary,
    Thread,
    ThreadSummary,
)
from ....domain.mailbox import MailboxService, find_folder
from ....domain.rights import Access
from ....errors import MailboxServiceError
from ...responses import download
from ...search import FIELDS, FLAGS, filter_from
from ...services import Mailbox
from ..deps import Viewer, account_of, accounts_for, emails_of
from ..errors import error_page
from ..filters import Field, FilterBar, Kind, filter_bar
from ..forms import REFUSED, first_problem
from ..navigation import list_url, mail_trail, mail_url, message_url
from ..refusals import sentence
from ..rights import mail_rights
from ..templates import PAGE_SIZE, page_links, render

router = APIRouter()

# Conversations on a page: each is read whole.
THREAD_PAGE = 20

# The search of every message list, by the API's query names (web.search).
SEARCH = Field("q", "Search text")
LABELS: dict[str, tuple[str, Kind]] = {
    "from": ("From", "text"),
    "to": ("To", "text"),
    "subject": ("Subject", "text"),
    "after": ("From day", "date"),
    "before": ("Before day", "date"),
    "unread": ("unread", "flag"),
    "starred": ("starred", "flag"),
    "has_attachments": ("with attachments", "flag"),
}
MAIL_FILTERS = tuple(Field(name, label, kind) for name, (label, kind) in LABELS.items())


def mail_bar(
    request: Request,
    extra: tuple[Field, ...] = (),
    keep: list[tuple[str, str]] | None = None,
) -> FilterBar:
    return filter_bar(request, (*extra, *MAIL_FILTERS), search=SEARCH, keep=keep or [])


def _search(request: Request) -> tuple[MessageFilter | None, dict[str, str], str]:
    """The filter the query asks for, the fields to fill the form with again,
    and what was wrong with it."""
    return _search_in(request.query_params)


def _search_in(
    query: Mapping[str, str],
) -> tuple[MessageFilter | None, dict[str, str], str]:
    """``_search`` of a query given as names and values."""
    fields = {k: query[k].strip() for k in (*FIELDS, *FLAGS) if k in query}
    fields = {k: v for k, v in fields.items() if v}
    try:
        return filter_from(fields), fields, ""
    except ValidationError as exc:
        return None, fields, sentence(first_problem(exc))


def _tree(folders: list[Folder]) -> list[tuple[Folder, int]]:
    """Folders in tree order, each with its depth."""
    children: dict[str | None, list[Folder]] = {}
    ids = {folder.id for folder in folders}
    for folder in folders:
        parent = folder.parent_id if folder.parent_id in ids else None
        children.setdefault(parent, []).append(folder)
    order = list(FolderRole)

    def key(folder: Folder) -> tuple[int, str]:
        rank = order.index(folder.role) if folder.role is not None else len(order)
        return rank, folder.name.lower()

    result: list[tuple[Folder, int]] = []

    def walk(parent: str | None, depth: int) -> None:
        for folder in sorted(children.get(parent, []), key=key):
            result.append((folder, depth))
            walk(folder.id, depth + 1)

    walk(None, 0)
    return result


@router.get("/mail")
async def all_mail(request: Request, caller: Viewer, mailbox: Mailbox) -> HTMLResponse:
    """Every account's messages of one role, newest first."""
    search, fields, problem = _search(request)
    role_name = request.query_params.get("folder") or FolderRole.INBOX.value
    try:
        role = FolderRole(role_name)
    except ValueError:
        role, problem = FolderRole.INBOX, f"Unknown folder: {role_name}"
    chosen = request.query_params.getlist("account")
    accounts = accounts_for(request, caller, "list_all_messages")
    page = await mailbox.list_all_messages(
        caller,
        account_ids=chosen or None,
        folder_role=role,
        search=search,
        limit=PAGE_SIZE,
        cursor=request.query_params.get("cursor"),
    )
    places = (
        Field(
            "folder",
            "Folder",
            "select",
            [(r.value, r.value) for r in FolderRole if r is not FolderRole.INBOX],
            blank=FolderRole.INBOX.value,
        ),
        Field("account", "Accounts", "checks", [(a.id, a.email) for a in accounts]),
    )
    return render(
        request,
        "pages/mail.html",
        page="mail",
        messages=page.items,
        incomplete=page.incomplete,
        pages=page_links(request, page.next_cursor),
        emails=emails_of(accounts),
        open_as="mail",
        selectable=False,
        chosen=chosen,
        role=role.value,
        bar=mail_bar(request, places),
        fields=fields,
        problem=problem,
    )


# The folder forms of an account's mail page, as a page shows them first:
# a new folder, and the name or parent of the one shown.
FOLDER_FORMS: dict[str, Any] = {
    # The form at the head of the folders, open with what was typed.
    "adding": False,
    "new": "",
    "new_parent": None,
    # The form at the folder shown, open with what was typed.
    "changing": False,
    "name": None,
    "parent": None,
}


@router.get("/accounts/{account_id}/mail")
async def account_mail(
    request: Request, caller: Viewer, account_id: str, mailbox: Mailbox
) -> HTMLResponse:
    """One folder of one account, beside the account's folders."""
    wanted = request.query_params.get("folder") or FolderRole.INBOX.value
    return await account_mail_page(request, caller, account_id, mailbox, wanted)


async def account_mail_page(
    request: Request,
    caller: Access,
    account_id: str,
    mailbox: MailboxService,
    wanted: str,
    typed: dict[str, Any] | None = None,
    err: str | None = None,
) -> HTMLResponse:
    """The folder ``wanted`` of one account. With ``typed`` a folder form
    shows what was typed (see ``FOLDER_FORMS``) and ``err`` why it was
    refused."""
    account = account_of(request, caller, account_id)
    folders = await mailbox.list_folders(caller, account_id)
    current = find_folder(folders, wanted)
    if current is None:
        return error_page(request, 404, f"The account has no folder {wanted}.")
    search, fields, problem = _search(request)
    can = mail_rights(account)
    # The ticked messages: only what the caller may do to many at once.
    batch = caller.batches("update_message", account_id)
    can.update(
        read_state=can["read_state"] and batch,
        star=can["star"] and batch,
        move=can["move"] and batch,
        change=can["change"] and batch,
        trash=can["trash"] and caller.batches("delete_message", account_id),
        purge=can["purge"] and caller.batches("delete_message_permanent", account_id),
    )
    cursor = request.query_params.get("cursor")
    by_threads = can["threads"] and request.query_params.get("view") == "threads"
    messages: list[MessageSummary] = []
    threads: list[ThreadSummary] = []
    if by_threads:
        listed = await mailbox.list_threads(
            caller, account_id, folder_id=current.id, limit=THREAD_PAGE, cursor=cursor
        )
        threads, more = listed.items, listed.next_cursor
    else:
        page = await mailbox.list_messages(
            caller,
            account_id,
            folder_id=current.id,
            search=search,
            limit=PAGE_SIZE,
            cursor=cursor,
        )
        messages, more = page.items, page.next_cursor
    return render(
        request,
        "pages/account_mail.html",
        page="accounts",
        status_code=REFUSED if err else 200,
        err=err,
        typed={**FOLDER_FORMS, **(typed or {})},
        account=account,
        tree=_tree(folders),
        current=current,
        trail=[*mail_trail(account), (_counted(current), None)],
        bar=mail_bar(request, keep=[("folder", current.id)]),
        messages=messages,
        threads=threads,
        tag_names={f.id: f.name for f in folders},
        views=_views(account_id, current.id) if can["threads"] else [],
        view="threads" if by_threads else "messages",
        pages=page_links(request, more),
        fields=fields,
        problem=problem,
        can=can,
        emails=None,
        open_as="mail",
        # A message opened from this list reads it again for its neighbours.
        list_query=None if by_threads else _list_of(request, current.id),
        selectable=not by_threads and (can["change"] or can["trash"] or can["purge"]),
        here=(
            path_and_query(str(request.url))
            if request.method == "GET"
            else mail_url(account_id, current.id)
        ),
    )


@router.get("/accounts/{account_id}/mail/{message_id}")
async def message(
    request: Request, caller: Viewer, account_id: str, message_id: str, mailbox: Mailbox
) -> HTMLResponse:
    account = account_of(request, caller, account_id)
    found = await mailbox.get_message(caller, account_id, message_id)
    folders = await _folders(caller, account_id, mailbox)
    names = {f.id: f.name for f in folders}
    folder = found.folder_ids[0] if found.folder_ids else None
    trail = mail_trail(account, (folder, names.get(folder, folder)) if folder else None)
    can = mail_rights(account)
    thread = (
        await _conversation(caller, account_id, found, mailbox)
        if can["thread"]
        else None
    )
    newer, older = await _neighbours(
        request, caller, account_id, mailbox, folders, message_id
    )
    # Every form of the page carries the list it was opened from, and the
    # two that take the message away go on to the next one of it.
    listed = request.query_params.get("list") or ""
    return render(
        request,
        "pages/message.html",
        neighbours=(older, newer),
        listed=listed,
        listing=list_url(account_id, listed)
        if listed
        else mail_url(account_id, folder),
        following=older or newer,
        page="accounts",
        account=account,
        trail=[*trail, (found.subject or "(no subject)", None)],
        message=found,
        body=plaintext.mail_text(found.text_body, found.html_body),
        from_html=bool(found.html_body) and not (found.text_body or "").strip(),
        tree=_tree(folders),
        in_trash=any(
            f.role is FolderRole.TRASH for f in folders if f.id in found.folder_ids
        ),
        thread=thread,
        others=[m for m in thread.messages if m.id != found.id] if thread else [],
        folder_names=names,
        can=can,
        can_raw=caller.allows("get_message_raw", account_id),
        can_attachment=caller.allows("get_attachment", account_id),
    )


@router.get("/accounts/{account_id}/threads/{thread_id}")
async def thread(
    request: Request, caller: Viewer, account_id: str, thread_id: str, mailbox: Mailbox
) -> HTMLResponse:
    """A conversation: its messages in every folder, oldest first. The
    breadcrumb leads back to the folder it was opened from."""
    account = account_of(request, caller, account_id)
    found = await mailbox.get_thread(caller, account_id, thread_id)
    folders = await _folders(caller, account_id, mailbox)
    names = {f.id: f.name for f in folders}
    wanted = request.query_params.get("folder")
    trail = mail_trail(account, (wanted, names[wanted]) if wanted in names else None)
    return render(
        request,
        "pages/thread.html",
        page="accounts",
        account=account,
        trail=[*trail, (found.subject or "(no subject)", None)],
        thread=found,
        thread_folders=[names.get(f, f) for f in found.folder_ids],
        messages=found.messages,
        folder_names=names,
        emails=None,
        selectable=False,
        open_as="mail",
        pages=(None, None),
        fields={},
    )


# What of a message list's query its message pages carry: the search and
# the cursor of its page. The folder goes along by its id.
_LIST_KEYS = frozenset((*FIELDS, *FLAGS, "cursor"))


def _list_of(request: Request, folder_id: str) -> str:
    """The list a message is opened from, as the value of its ``list``."""
    query = [(k, v) for k, v in request.query_params.items() if k in _LIST_KEYS]
    return urlencode([("folder", folder_id), *query])


async def _neighbours(
    request: Request,
    caller: Access,
    account_id: str,
    mailbox: MailboxService,
    folders: list[Folder],
    message_id: str,
) -> tuple[str | None, str | None]:
    """The newer and the older message of the list the message was opened
    from, read again with one call of the list. At the end of its page the
    older is the list's next page. Neither without that list, or when the
    message is no longer on it."""
    listed = request.query_params.get("list")
    if not listed:
        return None, None
    query = dict(parse_qsl(listed))
    current = find_folder(folders, query.get("folder", ""))
    search, _, problem = _search_in(query)
    if current is None or problem:
        return None, None
    try:
        page = await mailbox.list_messages(
            caller,
            account_id,
            folder_id=current.id,
            search=search,
            limit=PAGE_SIZE,
            cursor=query.get("cursor"),
        )
    except MailboxServiceError:
        return None, None
    ids = [m.id for m in page.items]
    if message_id not in ids:
        return None, None
    at = ids.index(message_id)

    def opened(other: str) -> str:
        return f"{message_url(account_id, other)}?{urlencode({'list': listed})}"

    newer = opened(ids[at - 1]) if at > 0 else None
    older = opened(ids[at + 1]) if at + 1 < len(ids) else None
    if older is None and page.next_cursor:
        rest = [(k, v) for k, v in query.items() if k != "cursor"]
        older = (
            f"{mail_url(account_id)}?{urlencode([*rest, ('cursor', page.next_cursor)])}"
        )
    return newer, older


async def _folders(
    caller: Access, account_id: str, mailbox: MailboxService
) -> list[Folder]:
    """The folders of the account, none where the caller may not list
    them."""
    if not caller.allows("list_folders", account_id):
        return []
    return await mailbox.list_folders(caller, account_id)


async def _conversation(
    caller: Access,
    account_id: str,
    message: Message,
    mailbox: MailboxService,
) -> Thread | None:
    """The conversation of a message, for the card of its other messages.
    None where there is none to show, or it cannot be read now: the
    message shows without it."""
    if message.thread_id is None:
        return None
    try:
        return await mailbox.get_thread(caller, account_id, message.thread_id)
    except MailboxServiceError:
        return None


def _views(account_id: str, folder_id: str) -> list[tuple[str, str, str]]:
    """The two ways to list a folder: key, label and address."""
    here = mail_url(account_id, folder_id)
    return [
        ("messages", "Messages", here),
        ("threads", "Conversations", f"{here}&view=threads"),
    ]


def _counted(folder: Folder) -> str:
    """A folder's name with how many messages it holds."""
    if folder.total is None:
        return folder.name
    unread = f", {folder.unread} unread" if folder.unread else ""
    return f"{folder.name} · {folder.total} messages{unread}"


@router.get("/accounts/{account_id}/mail/{message_id}/raw")
async def raw(
    caller: Viewer, account_id: str, message_id: str, mailbox: Mailbox
) -> Response:
    data = await mailbox.get_raw(caller, account_id, message_id)
    return download(data, f"{message_id}.eml", "message/rfc822")


@router.get("/accounts/{account_id}/mail/{message_id}/attachments/{attachment_id}")
async def attachment(
    caller: Viewer,
    account_id: str,
    message_id: str,
    attachment_id: str,
    mailbox: Mailbox,
) -> Response:
    found = await mailbox.get_attachment(caller, account_id, message_id, attachment_id)
    # Never rendered here, whatever type the sender claims. The API
    # answers the attachment's own type, for a program.
    return download(
        found.data, found.filename or attachment_id, "application/octet-stream"
    )
