"""Every unread message of one account marked read, through the REST API
of a running service.

    MAILBOX_SERVICE_TOKEN=... uv run python live/mailbox-service/mark_read.py
        --account ACCOUNT_ID [--url URL] [--folder FOLDER ...]
        [--apply --record FILE]
    MAILBOX_SERVICE_TOKEN=... uv run python live/mailbox-service/mark_read.py
        --account ACCOUNT_ID [--url URL] --undo FILE

Without ``--apply`` it only counts the unread messages and changes
nothing. With ``--apply`` it writes their ids to the file ``--record``
names first, then marks them read, up to 100 in one request
(``POST /v1/accounts/{account_id}/messages/batch``). ``--undo`` with that
file marks those messages unread again. ``--folder``, an id or a role
such as ``inbox``, given once or more, narrows it to those folders. The
token is ``MAILBOX_SERVICE_TOKEN``, or the file ``--token-file`` names,
of a user with ``mail.write`` on the account.

It prints counts alone, never a subject or a sender. It works on any
account the token reaches: on one that is no test account only on its
owner's word (golden rule 1 of CLAUDE.md).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from benethos_mailbox_client import SyncMailboxClient

BATCH = 100
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def token(args: argparse.Namespace) -> str:
    if args.token_file:
        return args.token_file.read_text(encoding="utf-8").strip()
    found = os.environ.get("MAILBOX_SERVICE_TOKEN", "").strip()
    if not found:
        sys.exit("mark_read: set MAILBOX_SERVICE_TOKEN or pass --token-file")
    return found


def client(args: argparse.Namespace) -> SyncMailboxClient:
    """A client of the service. Plain http only on this machine."""
    url = urlsplit(args.url)
    if url.scheme == "http" and url.hostname not in LOOPBACK:
        sys.exit("mark_read: plain http only for a service on this machine")
    return SyncMailboxClient(
        base_url=args.url, token=token(args), allow_http=url.scheme == "http"
    )


def unread_ids(
    mailbox: SyncMailboxClient, account: str, folders: list[str]
) -> list[str]:
    """The ids of the unread messages, of ``folders`` or of the whole
    account, each once and newest first."""
    found: dict[str, None] = {}
    chosen: list[str | None] = [*folders] if folders else [None]
    for folder in chosen:
        cursor = None
        while True:
            page = mailbox.list_messages(
                account, folder=folder, unread=True, limit=100, cursor=cursor
            )
            found.update((m.id, None) for m in page.items if m.unread)
            cursor = page.next_cursor
            if not cursor:
                break
    return list(found)


def mark(
    mailbox: SyncMailboxClient, account: str, ids: list[str], unread: bool
) -> None:
    done = 0
    failed: Counter[str] = Counter()
    for start in range(0, len(ids), BATCH):
        outcome = mailbox.update_messages(
            account, ids[start : start + BATCH], unread=unread
        )
        done += len(outcome.done)
        failed.update(f.code for f in outcome.failed)
        print(f"mark_read: {min(start + BATCH, len(ids))} of {len(ids)} sent")
    state = "unread" if unread else "read"
    print(f"mark_read: {done} marked {state}, {sum(failed.values())} failed")
    for code, count in sorted(failed.items()):
        print(f"mark_read:   {count} failed with {code}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", required=True, help="the account's id")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--token-file", type=Path)
    parser.add_argument(
        "--folder", action="append", default=[], help="an id or a role, repeatable"
    )
    parser.add_argument("--apply", action="store_true", help="mark them read")
    parser.add_argument("--record", type=Path, help="where --apply writes the ids")
    parser.add_argument("--undo", type=Path, help="mark the ids of this file unread")
    args = parser.parse_args()
    if args.apply and not args.record:
        sys.exit("mark_read: --apply needs --record FILE, for --undo")
    if args.apply and args.undo:
        sys.exit("mark_read: --apply or --undo, not both")
    with client(args) as mailbox:
        if args.undo:
            ids = args.undo.read_text(encoding="utf-8").split()
            mark(mailbox, args.account, ids, unread=True)
            return
        ids = unread_ids(mailbox, args.account, args.folder)
        print(f"mark_read: {len(ids)} unread messages")
        if not args.apply or not ids:
            return
        if args.record.exists():
            sys.exit(f"mark_read: {args.record} exists, choose another file")
        args.record.write_text("\n".join(ids) + "\n", encoding="utf-8")
        print(f"mark_read: their ids in {args.record}")
        mark(mailbox, args.account, ids, unread=False)


if __name__ == "__main__":
    main()
