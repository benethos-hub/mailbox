"""Reading mail: every account's inbox together, one account's folders and
messages or conversations, a conversation, a message with the others of
its conversation, its attachments and its original.

Mail is foreign content. A body is shown as text, escaped like everything
else. An HTML-only mail shows as the text made from its HTML, never as
HTML. An attachment or the original is only ever downloaded, never shown
on this origin.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from benethos_mailbox_common.values import text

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
from ...services import Mailbox
from ..bodies import body_of
from ..deps import Viewer, account_of, accounts_for, emails_of
from ..errors import error_page
from ..filters import Field, FilterBar, Kind, filter_bar
from ..forms import REFUSED
from ..message_lists import (
    folder_list,
    from_search,
    neighbours,
    search_in,
    search_list,
)
from ..navigation import list_url, mail_trail, mail_url
from ..rights import mail_rights
from ..templates import PAGE_SIZE, page_links, render
from .outbox import waiting_sends

router = APIRouter()

# The folders listed by their recipients: the sender is the account.
ADDRESSED = (FolderRole.SENT, FolderRole.DRAFTS)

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
    path: str | None = None,
) -> FilterBar:
    fields = (*extra, *MAIL_FILTERS)
    return filter_bar(request, fields, search=SEARCH, keep=keep or [], path=path)


def _search(request: Request) -> tuple[MessageFilter | None, dict[str, str], str]:
    """The filter the query asks for, the fields to fill the form with again,
    and what was wrong with it."""
    return search_in(request.query_params)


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
        open_as="drafts" if role is FolderRole.DRAFTS else "mail",
        # A message opened from here walks the hits and comes back to them.
        list_query=None if role is FolderRole.DRAFTS else search_list(request),
        addressed=role in ADDRESSED,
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
    drafting = current.role is FolderRole.DRAFTS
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
    # A refused folder form shows the page at its own address, whose links
    # still lead to the mail.
    listing = mail_url(account_id)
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
        trail=[*mail_trail(caller, account), (_counted(current), None)],
        bar=mail_bar(request, keep=[("folder", current.id)], path=listing),
        listing=listing,
        messages=messages,
        threads=threads,
        tag_names={f.id: f.name for f in folders},
        views=_views(account_id, current.id) if can["threads"] else [],
        view="threads" if by_threads else "messages",
        pages=page_links(
            request,
            more,
            listing,
            None if request.method == "GET" else [("folder", current.id)],
        ),
        fields=fields,
        problem=problem,
        can=can,
        emails=None,
        # A draft opens the mail form, from the folder as from Drafts.
        open_as="drafts" if drafting else "mail",
        # A message opened from this list reads it again for its neighbours.
        list_query=None if by_threads or drafting else folder_list(request, current.id),
        addressed=current.role in ADDRESSED,
        queued=waiting_sends(caller, account_id, mailbox) if drafting else {},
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
    # Every form of the page carries the list it was opened from, and the
    # two that take the message away go on to the next one of it.
    listed = request.query_params.get("list") or ""
    searched = from_search(listed)
    trail = (
        [("Mail search", list_url(account_id, listed))]
        if searched
        else mail_trail(
            caller, account, (folder, names.get(folder, folder)) if folder else None
        )
    )
    can = mail_rights(account)
    thread = (
        await _conversation(caller, account_id, found, mailbox)
        if can["thread"]
        else None
    )
    newer, older = await neighbours(
        caller, account_id, mailbox, folders, message_id, listed
    )
    return render(
        request,
        "pages/message.html",
        neighbours=(older, newer),
        listed=listed,
        listing=list_url(account_id, listed)
        if listed
        else mail_url(account_id, folder),
        following=older or newer,
        page="mail" if searched else "accounts",
        account=account,
        trail=[*trail, (found.subject or "(no subject)", None)],
        message=found,
        body=await body_of(request, caller, account_id, found),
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
    trail = mail_trail(
        caller, account, (wanted, names[wanted]) if wanted in names else None
    )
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
    return f"{folder.name} · {text.plural(folder.total, 'message')}{unread}"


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
