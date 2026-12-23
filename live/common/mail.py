"""Finding a test mail through the API, the change feed of a message,
the thread of a message, deleting test mail for good, and the folders a
cut off run left. Through the Python client, or the HTTP client a check
holds."""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Sequence
from typing import Any
from urllib.parse import quote

from benethos_mailbox_client import ApiError, MessageSummary, SyncMailboxClient

from .run import polled


def messages_with_subject(
    mailbox: SyncMailboxClient,
    account_id: str,
    subject: str,
    folder: str | None = None,
    tries: int = 10,
    pause: float = 3.0,
) -> list[MessageSummary]:
    """The messages with exactly ``subject`` in the account, polled through
    the API until one is there. Delivery takes a moment."""

    def look() -> list[MessageSummary]:
        page = mailbox.list_messages(
            account_id, subject=subject, folder=folder, limit=10
        )
        return [m for m in page.items if m.subject == subject]

    return polled(look, tries, pause) or []


def feed_types(
    mailbox: SyncMailboxClient,
    account_id: str,
    since: str,
    message_id: str,
    wait: float = 0.0,
) -> list[str]:
    """The types the change feed names for one message since ``since``,
    asked until it names one or ``wait`` seconds have passed."""
    deadline = time.monotonic() + wait
    while True:
        try:
            found = mailbox.list_changes(account_id, since=since, limit=200)
        except ApiError as exc:
            return [f"status {exc.status}"]
        types = [c.type for c in found.changes if c.id == message_id]
        if types or time.monotonic() > deadline:
            return types
        time.sleep(5)


def thread_holds(client: Any, base: str, message_id: str) -> tuple[bool, str]:
    """Whether the thread a message names holds it, read through the API
    below ``base`` (``/v1/accounts/{id}``), and what the answers were."""
    found = client.get(f"{base}/messages/{message_id}")
    thread_id = found.json().get("thread_id") if found.status_code == 200 else None
    if not thread_id:
        return False, f"{found.status_code}, no thread"
    thread = client.get(f"{base}/threads/{quote(thread_id, safe='')}")
    ids = (
        [m["id"] for m in thread.json().get("messages", [])]
        if thread.status_code == 200
        else []
    )
    return message_id in ids, f"{thread.status_code}, {len(ids)} message(s)"


def delete_for_good(
    mailbox: SyncMailboxClient,
    places: Sequence[tuple[str, str | None]],
    subject: str,
    matches: Callable[[str], bool] | None = None,
) -> int:
    """The messages of each ``(account id, folder)``, the inbox for None,
    whose subject is ``subject``, or for which ``matches`` holds, deleted
    for good. Answers how many."""
    fits = matches or (lambda found: found == subject)
    removed = 0
    for account_id, folder in places:
        page = mailbox.list_messages(
            account_id, folder=folder, subject=subject, limit=50
        )
        for message in page.items:
            if fits(message.subject or ""):
                mailbox.delete_message(account_id, message.id, permanent=True)
                removed += 1
    return removed


def sweep(
    mailbox: SyncMailboxClient,
    places: Sequence[tuple[str, str | None]],
    subject: str,
) -> None:
    """What a check left of its mails, deleted for good: a mail that
    arrived after the check gave up, or one of an earlier run. Its mails
    start with ``subject``, a reply with "Re: " before it."""
    removed = delete_for_good(
        mailbox,
        places,
        subject,
        matches=lambda found: found.removeprefix("Re: ").startswith(subject),
    )
    if removed:
        print(f"      cleanup: {removed} mail(s) of the check deleted for good")


def remove_folders(
    mailbox: SyncMailboxClient, account_id: str, names: Collection[str]
) -> None:
    """The empty folders of these names, and the ones inside them, that a
    run cut off half way left. With the name taken, no later run could
    make its folder."""
    listed = mailbox.list_folders(account_id)
    old = {f.id for f in listed if f.name in names}
    inside = [f for f in listed if f.parent_id in old and f.id not in old]
    for folder in (*inside, *(f for f in listed if f.id in old)):
        if not folder.total:
            mailbox.delete_folder(account_id, folder.id)
