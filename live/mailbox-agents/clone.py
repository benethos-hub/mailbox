"""A copy of a mailbox into an account of its own in a Stalwart, connected
to a mailbox service, for a run of the agents on real mail that changes
nothing where the mail came from.

    uv run python live/mailbox-agents/clone.py --name NAME [--days 30|all]
        [--folder PATH ...] [--skip-folder PATH ...] [--connections 1-4]
        [--target FILE]
    uv run python live/mailbox-agents/clone.py --name NAME --list-folders
    uv run python live/mailbox-agents/clone.py --name NAME --remove

Each copy has a name and a folder of its own, ``CLONE_DIR/NAME/``. Its
owner names the source in ``source.env`` there, never printed, in one of
two ways:

- an account of a mailbox service, ``SERVICE_URL``, ``ACCOUNT_ID`` and
  ``SERVICE_TOKEN``, a token of a user with ``mail.read`` on that account
  and no other right. The script stops for a token that may do more. It
  reads through the REST API alone, the messages as they came with
  ``GET .../raw``, so every provider the service connects can be a
  source. The safer way, and the slower: the service reads at the pace
  of the provider.
- a mailbox over IMAP directly, ``IMAP_HOST``, ``IMAP_PORT`` (993 when
  unset), ``IMAP_USER`` and ``IMAP_PASSWORD``, and ``IMAP_CA`` for a
  server with a CA of its own, counted from the copy's folder. It reads
  over implicit TLS, every folder with ``EXAMINE``, every message with
  ``BODY.PEEK``. Faster, but the password could do more than read.

Either way nothing is changed where the mail is. A copy keeps the way it
began with, as its record holds the ids of that source.

Without ``--folder`` it copies the inbox, sent mail and the folders
without a role. Trash, junk, drafts, the archive and the folder of all
mail stay out, with the folders below them. ``--folder`` takes the
folders named, by their path from the top such as ``Projects/Harbor``,
with those below, ``--skip-folder`` leaves such folders out.
``--list-folders`` writes every folder of the source to ``folders.txt``
in the copy's folder, with its role, its count and whether a copy takes
it, and copies nothing. A message keeps its date and whether it was
read, answered or flagged, no other keyword.

The copy goes to the account ``NAME@DOMAIN`` that the script makes in
the target's Stalwart, with a random password, into folders of the same
names. The account is connected to the target's mailbox service, with a
user ``NAME`` of ``mail.read``, ``mail.write`` and ``drafts`` on it and a
token for that user, made by the administrator of that service through a
token of one day that is revoked again. ``clone.env`` then holds the
settings of the agents for the copy, the instance ``NAME``, the stage
``shadow`` and the model gateway of the target's ``AGENT_ENV``, and
``data/`` is meant for their state files. The target is the live setup
of containers/live/mailbox-agents/, or what ``--target`` names, keys of
``agents_common.clone_target.DEFAULTS``.

``copied.txt`` records each message copied. A further run of the same
name copies only what is missing: it goes on after a run cut off, and
takes the mail that came since. ``--connections`` copies over that many
connections at once. ``--remove`` deletes the user, the account in the
service and the account the script made in Stalwart, never one of the
same name it did not make, and the copy's folder with everything in it:
the record, the state of the agents and the source's token are gone.

It prints counts, never a folder name, a sender or a subject: the copy is
real mail. setup.sh of the live setup stops while ``secrets/clone/``
exists.
"""

from __future__ import annotations

import argparse
import os
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from agents_common.clone_copy import (
    Record,
    copy_all,
    make_folders,
    sent_folder,
)
from agents_common.clone_imap import IMAP_KEYS, open_imap
from agents_common.clone_service import SERVICE_KEYS, open_service
from agents_common.clone_source import (
    Found,
    RefusedError,
    Source,
    SourceFolder,
    chosen_folders,
    copy_path,
)
from agents_common.clone_target import (
    Copy,
    Target,
    connect,
    connected,
    load_target,
    made_of,
    make_stalwart_account,
    note_made,
    open_copy,
    remove,
    stalwart_account,
    stalwart_context,
)
from common.envfile import read_env_file

from benethos_mailbox_agents.settings.model import INSTANCE_FORM

MOST_CONNECTIONS = 4


def wait_for(
    url: str, seconds: float = 120, context: ssl.SSLContext | None = None
) -> None:
    """Until ``url`` answers: the containers start after a while. A TLS
    that fails ends the wait at once, since waiting does not mend it."""
    end = time.monotonic() + seconds
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5, context=context):
                return
        except OSError as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            if isinstance(reason, ssl.SSLError):
                sys.exit(f"clone: the TLS of {url} fails: {reason}")
            if time.monotonic() > end:
                sys.exit(f"clone: {url} does not answer, is the target up?")
            time.sleep(2)


def wait_for_target(target: Target) -> None:
    wait_for(f"{target.service_url}/health")
    wait_for(f"{target.stalwart_url}/jmap/session", context=stalwart_context(target))


def days_back(value: str) -> int | None:
    """``--days``: a number of days, 1 or more, or ``all``."""
    if value == "all":
        return None
    if not value.isdigit() or int(value) < 1:
        raise argparse.ArgumentTypeError("1 or more, or all")
    return int(value)


def open_source(path: Path) -> Source:
    """The source ``path`` names: a mailbox service by ``SERVICE_URL``, a
    mailbox over IMAP by ``IMAP_HOST``, never both."""
    if not path.is_file():
        sys.exit(
            f"clone: write {path} first, with {', '.join(SERVICE_KEYS)} for an"
            f" account of a mailbox service, or {', '.join(IMAP_KEYS)} for IMAP"
        )
    env = read_env_file(path)
    if env.get("SERVICE_URL") and env.get("IMAP_HOST"):
        sys.exit(f"clone: {path.name} names a service and IMAP, keep one of them")
    if env.get("IMAP_HOST"):
        return open_imap(path, env)
    return open_service(path, env)


def same_source(copy: Copy, source: Source) -> None:
    """Stops where the copy began with another kind of source, and notes
    the kind where the copy is new."""
    began = made_of(copy).get("source")
    if began and began != source.kind:
        sys.exit(
            f"clone: the copy {copy.name} began with a source of {began},"
            " run --remove first"
        )
    if not began:
        note_made(copy, source=source.kind)


def list_folders(copy: Copy, only: list[str], skip: list[str]) -> None:
    """Every folder of the source into ``folders.txt``, counts on the screen."""
    with open_source(copy.source) as source:
        every = source.folders()
    taken = chosen_folders(every, only, skip)
    chosen = {f.id for f in taken}
    lines = [
        "\t".join(
            (
                f.path,
                f.role or "-",
                "?" if f.total is None else str(f.total),
                "taken" if f.id in chosen else "left out",
            )
        )
        for f in every
    ]
    copy.listing.write_text(
        "\n".join(["path\trole\tmessages\tcopy", *lines, ""]), "utf-8"
    )
    print(
        f"clone: {len(every)} folders, {len(taken)} taken,"
        f" listed in {copy.listing.name}"
    )


def ensure_account(target: Target, copy: Copy) -> str:
    """The password of the copy's account in Stalwart, the account made
    where it is missing."""
    made = made_of(copy)
    password = made.get("password")
    found = stalwart_account(target, copy.name)
    if found is not None and not password:
        sys.exit(
            f"clone: Stalwart has an account {copy.name} the script did not make,"
            " choose another --name"
        )
    if not password:
        password = secrets.token_urlsafe(24)
        note_made(copy, password=password)
    if found is None:
        note_made(copy, stalwart=make_stalwart_account(target, copy.name, password))
    else:
        if "stalwart" not in made:
            note_made(copy, stalwart=found)
        print(f"clone: the copy {copy.name} exists, it takes what is missing")
    return password


def to_copy(
    copy: Copy, folders: list[SourceFolder], since: date | None, sent: str
) -> list[tuple[Found, str]]:
    """The messages still to copy, each with its folder in the copy, and a
    count per folder on the screen."""
    record = Record(copy.record)
    found: list[tuple[Found, str]] = []
    with open_source(copy.source) as source:
        for number, folder in enumerate(folders, 1):
            listed = list(source.messages(folder, since))
            new = [m for m in listed if m not in record]
            print(
                f"clone: folder {number} of {len(folders)}: {len(listed)} messages,"
                f" {len(new)} to copy"
            )
            found += [(m, copy_path(folder, sent)) for m in new]
    return found


def run(target: Target, copy: Copy, args: argparse.Namespace) -> None:
    with open_source(copy.source) as source:
        same_source(copy, source)
        folders = chosen_folders(source.folders(), args.folder, args.skip_folder)
    wait_for_target(target)
    password = ensure_account(target, copy)
    since = date.today() - timedelta(days=args.days) if args.days else None
    imap = open_copy(target, copy, password)
    try:
        sent = sent_folder(imap)
        make_folders(imap, sorted({copy_path(f, sent) for f in folders}))
    finally:
        imap.logout()
    todo = to_copy(copy, folders, since, sent)
    days = f"the last {args.days} days" if args.days else "all days"
    print(f"clone: {len(todo)} messages of {days} to copy")
    counts = copy_all(
        todo,
        source=lambda: open_source(copy.source),
        target=lambda: open_copy(target, copy, password),
        record=Record(copy.record),
        connections=args.connections,
    )
    print(
        f"clone: {counts.copied} messages copied, {counts.missed} the source"
        f" could not give, {counts.refused} the copy refused"
    )
    if not connected(copy):
        connect(target, copy, password)
    print(f"clone: the settings of the agents in {copy.settings.name} of the copy")


def main() -> None:
    # What a copy keeps is readable by its owner alone: a token, a password
    # and the names of real folders.
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", default="clone", help="the copy, clone by default")
    parser.add_argument(
        "--target", type=Path, help="a target file, else the live setup"
    )
    parser.add_argument(
        "--days", type=days_back, default=30, help="days back or all, 30 by default"
    )
    parser.add_argument(
        "--folder", action="append", default=[], help="only this folder, and below"
    )
    parser.add_argument(
        "--skip-folder", action="append", default=[], help="not this folder, nor below"
    )
    parser.add_argument(
        "--connections", type=int, default=1, help="connections at once, 1 to 4"
    )
    parser.add_argument(
        "--list-folders", action="store_true", help="list the folders, copy nothing"
    )
    parser.add_argument("--remove", action="store_true", help="delete the copy")
    args = parser.parse_args()
    if not INSTANCE_FORM.fullmatch(args.name):
        sys.exit(
            "clone: a name is lower case letters, digits and dashes, a letter first"
        )
    if not 1 <= args.connections <= MOST_CONNECTIONS:
        sys.exit(f"clone: --connections is 1 to {MOST_CONNECTIONS}")
    target = load_target(args.target)
    copy = Copy(args.name, target.folder / args.name)
    try:
        if args.remove:
            wait_for_target(target)
            remove(target, copy)
        elif args.list_folders:
            list_folders(copy, args.folder, args.skip_folder)
        else:
            run(target, copy, args)
    except RefusedError as exc:
        sys.exit(f"clone: {exc}")


if __name__ == "__main__":
    main()
