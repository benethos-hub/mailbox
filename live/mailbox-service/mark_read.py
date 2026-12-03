"""Every unread message of one account marked read, through the REST API
of a running service.

    uv run python live/mailbox-service/mark_read.py --env-file FILE
        [--folder FOLDER ...] [--apply --record FILE]
    uv run python live/mailbox-service/mark_read.py --env-file FILE --undo FILE

The env file names the service, the token and the account, and nothing
else is read for them, not the variables of the shell:

    MAILBOX_SERVICE_URL=http://127.0.0.1:8080
    MAILBOX_SERVICE_TOKEN=mbx_...
    MAILBOX_ACCOUNT_ID=acc_...

The token is one of a user with ``mail.write`` on the account. Plain http
only for a service on this machine.

Without ``--apply`` it only counts the unread messages and changes
nothing. With ``--apply`` it writes their ids to the file ``--record``
names first, then marks them read, up to 100 in one request
(``POST /v1/accounts/{account_id}/messages/batch``). ``--undo`` with that
file marks those messages unread again. ``--folder``, an id or a role
such as ``inbox``, given once or more, narrows it to those folders, not
with ``--undo``. The exit code is 1 when a message could not be marked.

It prints counts alone, never a subject, a sender or a value of the env
file. It works on any account the token reaches: on one that is no test
account only on its owner's word (golden rule 1 of CLAUDE.md).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from common.accounts import unquoted

from benethos_mailbox_client import SyncMailboxClient

BATCH = 100
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
NAMES = ("MAILBOX_SERVICE_URL", "MAILBOX_SERVICE_TOKEN", "MAILBOX_ACCOUNT_ID")


@dataclass(frozen=True)
class Target:
    """The service, the token and the account of the env file."""

    url: str
    token: str
    account: str


def read_target(path: Path) -> Target:
    """The three settings of the env file at ``path``. Exits when the file
    or one of them is missing."""
    if not path.is_file():
        sys.exit(f"mark_read: no env file at {path}")
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            found[key.strip()] = unquoted(value)
    missing = [name for name in NAMES if not found.get(name)]
    if missing:
        sys.exit(f"mark_read: {path.name} lacks {', '.join(missing)}")
    url = found["MAILBOX_SERVICE_URL"]
    parts = urlsplit(url)
    if parts.scheme == "http" and parts.hostname not in LOOPBACK:
        sys.exit("mark_read: plain http only for a service on this machine")
    return Target(url, found["MAILBOX_SERVICE_TOKEN"], found["MAILBOX_ACCOUNT_ID"])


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


def mark(mailbox: SyncMailboxClient, account: str, ids: list[str], unread: bool) -> int:
    """``ids`` marked unread or read, and the number that failed."""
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
    return sum(failed.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--env-file", type=Path, required=True, help="service, token, account"
    )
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
    if args.folder and args.undo:
        sys.exit("mark_read: --undo takes the ids of its file, no --folder")
    target = read_target(args.env_file)
    with SyncMailboxClient(
        base_url=target.url,
        token=target.token,
        allow_http=urlsplit(target.url).scheme == "http",
    ) as mailbox:
        if args.undo:
            ids = args.undo.read_text(encoding="utf-8").split()
            failed = mark(mailbox, target.account, ids, unread=True)
        else:
            ids = unread_ids(mailbox, target.account, args.folder)
            print(f"mark_read: {len(ids)} unread messages")
            if not args.apply or not ids:
                return
            if args.record.exists():
                sys.exit(f"mark_read: {args.record} exists, choose another file")
            args.record.write_text("\n".join(ids) + "\n", encoding="utf-8")
            print(f"mark_read: their ids in {args.record}")
            failed = mark(mailbox, target.account, ids, unread=False)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
