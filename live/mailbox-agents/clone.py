"""A copy of a mailbox into an account of its own in the live setup of
containers/live/mailbox-agents/, for a run of the agents on real mail that
changes nothing where the mail came from.

    uv run python live/mailbox-agents/clone.py [--days 30]
    uv run python live/mailbox-agents/clone.py --remove

The mailbox to copy is named in
``containers/live/mailbox-agents/secrets/clone/source.env``, written by its
owner and never printed: ``IMAP_HOST``, ``IMAP_PORT`` (993 when unset),
``IMAP_USER`` and ``IMAP_PASSWORD``, and ``IMAP_CA`` for a server with a
local test CA of its own, such as containers/test-mail-server/. The
script reads it over IMAP with implicit TLS, every folder opened
read-only with ``EXAMINE`` and every
message fetched with ``BODY.PEEK``, so not even a message's ``\\Seen``
changes there. It copies the mail of the last ``--days`` days of the
inbox, of sent mail and of the folders without a role. Trash, junk,
drafts, the archive and the virtual folders of a provider stay out,
with the folders below them. A
message keeps its date and the flags ``\\Seen``, ``\\Answered`` and
``\\Flagged``, no other keyword.

The copy goes to the account ``clone@agents.test`` that the script makes
in the setup's Stalwart, with a random password, into folders of the same
names. The account is connected to the setup's mailbox service, with a
user ``clone`` of ``mail.read``, ``mail.write`` and ``drafts`` on it and a
token for that user, made by the administrator of the setup through a
token of one day that is revoked again. ``secrets/clone/clone.env`` then
holds the settings of the agents for the copy, the stage ``shadow`` and
the model gateway of ``secrets/agent.env``, and ``secrets/clone/data/``
is meant for their state files.

``--remove`` deletes the user, the account in the service and in Stalwart,
and the folder ``secrets/clone/`` with everything in it: the copy, the
state of the agents and the source's password are gone.

It prints counts, never a folder name, a sender or a subject: the copy is
real mail. It counts the messages of each folder first, then names every
100 copied the share done and the minutes left. setup.sh stops while
``secrets/clone/`` exists.
"""

from __future__ import annotations

import argparse
import base64
import imaplib
import json
import re
import secrets
import shutil
import ssl
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import httpx
from agents_common import LIVE, LIVE_PORT  # beside this script
from agents_common.stalwart import (
    IMAPS_PORT,
    STALWART,
    admin_jmap,
    test_ca_context,
)
from common.admin import made_user, ui_sign_in, ui_token
from common.envfile import read_env_file

from benethos_mailbox_client import ApiError, SyncMailboxClient

SECRETS = LIVE / "secrets"
CLONE = SECRETS / "clone"
SOURCE = CLONE / "source.env"
SETTINGS = CLONE / "clone.env"
MADE = CLONE / "made.json"
SERVICE = f"http://127.0.0.1:{LIVE_PORT}"
DOMAIN = "agents.test"
NAME = "clone"
ADDRESS = f"{NAME}@{DOMAIN}"
RIGHTS = ["mail.read", "mail.write", "drafts"]
# The settings of agent.env the copy shares: the model gateway.
SHARED = (
    "MAILBOX_AGENTS_GATEWAY_URL",
    "MAILBOX_AGENTS_GATEWAY_KEY",
    "MAILBOX_AGENTS_MODEL",
    "MAILBOX_AGENTS_GATEWAY_TIMEOUT_SECONDS",
)
KEPT_FLAGS = ("\\Seen", "\\Answered", "\\Flagged")
# The roles of RFC 6154 whose folders stay out with the folders below
# them, and the flags of a folder that cannot be opened, whose folders
# below are copied.
ROLES_LEFT_OUT = {"\\trash", "\\junk", "\\drafts", "\\archive", "\\all"}
ROLES_LEFT_OUT |= {"\\flagged", "\\important"}
LEFT_OUT = ROLES_LEFT_OUT | {"\\noselect", "\\nonexistent"}
# The same by name, for a server that names no role, lower case.
LEFT_OUT_NAMES = {
    "trash", "deleted items", "deleted messages", "papierkorb", "gelöscht",
    "gelöschte objekte", "gelöschte elemente", "spam", "junk", "junk e-mail",
    "drafts", "entwürfe", "archive", "archiv", "outbox", "postausgang",
}  # fmt: skip
SENT_NAMES = {"sent", "sent items", "sent messages", "gesendet"}
SENT_NAMES |= {"gesendete objekte", "gesendete elemente"}
BATCH = 25
EVERY = 100  # messages between two lines of progress


@dataclass(frozen=True)
class Folder:
    """A folder of the source: its name there, its path in the copy."""

    name: str
    path: str


def decoded(name: str) -> str:
    """A folder name of IMAP, modified UTF-7 (RFC 3501 5.1.3), as text."""

    def one(found: re.Match[str]) -> str:
        part = found.group(1)
        if not part:
            return "&"
        padded = part.replace(",", "/") + "=" * (-len(part) % 4)
        return base64.b64decode(padded).decode("utf-16-be")

    return re.sub(r"&([^-]*)-", one, name)


def quoted(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def listed(imap: imaplib.IMAP4) -> list[tuple[set[str], str, str]]:
    """The folders LIST names: their flags in lower case, the delimiter, the
    name as the server writes it."""
    status, lines = imap.list()
    if status != "OK":
        sys.exit("clone: LIST failed")
    found = []
    for line in lines:
        if isinstance(line, tuple):  # a name sent as a literal
            head, name = line[0].decode(), line[1].decode()
        elif line:
            head, name = line.decode(), ""
        else:
            continue
        parsed = re.match(r'\(([^)]*)\) ("(?:[^"\\]|\\.)*"|NIL) ?(.*)', head)
        if not parsed:
            continue
        delimiter = parsed.group(2).strip('"').replace("\\\\", "\\")
        if not name:
            name = parsed.group(3).strip()
            if name.startswith('"'):
                name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        flags = {flag.lower() for flag in parsed.group(1).split()}
        found.append((flags, "" if delimiter == "NIL" else delimiter, name))
    return found


def personal_prefix(imap: imaplib.IMAP4) -> str:
    """The prefix of the personal namespace, such as ``INBOX.``, or ''."""
    try:
        status, data = imap.namespace()
    except imaplib.IMAP4.error:
        return ""
    found = re.match(rb'\(\("([^"]*)"', data[0] or b"") if status == "OK" else None
    return found.group(1).decode() if found else ""


def left_out_by_name(name: str, delimiter: str) -> bool:
    """Whether the last part of ``name`` is one of :data:`LEFT_OUT_NAMES`."""
    return decoded(name.split(delimiter)[-1]).lower() in LEFT_OUT_NAMES


def source_folders(imap: imaplib.IMAP4, sent: str) -> list[Folder]:
    """The folders of the source to copy, each with its path in the copy:
    the inbox, sent mail into ``sent``, and every folder without a role
    that lies below none of the folders left out by their role or name."""
    prefix = personal_prefix(imap)
    folders = listed(imap)
    below = tuple(
        name + delimiter
        for flags, delimiter, name in folders
        if delimiter and (flags & ROLES_LEFT_OUT or left_out_by_name(name, delimiter))
    )
    chosen = []
    for flags, delimiter, name in folders:
        last = decoded(name.split(delimiter)[-1] if delimiter else name).lower()
        if flags & LEFT_OUT or last in LEFT_OUT_NAMES or name.startswith(below):
            continue
        if name.upper() == "INBOX":
            chosen.append(Folder(name, "INBOX"))
        elif "\\sent" in flags or last in SENT_NAMES:
            chosen.append(Folder(name, sent))
        else:
            inner = name.removeprefix(prefix) if prefix != "INBOX" else name
            parts = inner.split(delimiter) if delimiter else [inner]
            chosen.append(Folder(name, "/".join(p.replace("/", "-") for p in parts)))
    return chosen


def open_source() -> imaplib.IMAP4_SSL:
    if not SOURCE.is_file():
        sys.exit(
            f"clone: write {SOURCE.relative_to(LIVE)} first, with IMAP_HOST,"
            " IMAP_PORT, IMAP_USER and IMAP_PASSWORD"
        )
    env = read_env_file(SOURCE)
    missing = [k for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD") if not env.get(k)]
    if missing:
        sys.exit(f"clone: {SOURCE.name} lacks {', '.join(missing)}")
    if env.get("IMAP_CA"):
        context = test_ca_context(Path(env["IMAP_CA"]))
    else:
        context = ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(
        env["IMAP_HOST"],
        int(env.get("IMAP_PORT") or 993),
        ssl_context=context,
        timeout=60,
    )
    imap.login(env["IMAP_USER"], env["IMAP_PASSWORD"])
    return imap


def open_copy(password: str) -> imaplib.IMAP4_SSL:
    context = test_ca_context()
    imap = imaplib.IMAP4_SSL("127.0.0.1", IMAPS_PORT, ssl_context=context, timeout=60)
    imap.login(ADDRESS, password)
    return imap


def fetched(data: list) -> list[tuple[bytes, bytes]]:
    """The answer of a FETCH as (its items, the message) per message. A
    server may send FLAGS after the message, so what follows a literal
    counts to its items."""
    found: list[list[bytes]] = []
    for part in data:
        if isinstance(part, tuple):
            found.append([part[0], part[1]])
        elif isinstance(part, bytes) and found:
            found[-1][0] += part
    return [(items, message) for items, message in found]


def progress(done: int, total: int, seconds: float) -> str:
    """A line of how far the copy is: the share, the pace, the minutes left."""
    rate = done / max(seconds, 1e-9)
    return (
        f"clone: {done} of {total} messages, {100 * done // max(total, 1)} %,"
        f" {rate:.1f} a second, about {(total - done) / rate / 60:.0f} min left"
    )


def found_uids(source: imaplib.IMAP4, folder: Folder, since: date) -> list[bytes]:
    """The UIDs of the messages of ``folder`` since ``since``, with EXAMINE."""
    status, _ = source.select(quoted(folder.name), readonly=True)
    if status != "OK":
        return []
    status, data = source.uid("SEARCH", "SINCE", since.strftime("%d-%b-%Y"))
    return data[0].split() if status == "OK" and data and data[0] else []


def copy_folder(
    source: imaplib.IMAP4, copy: imaplib.IMAP4, folder: Folder, uids: list[bytes]
) -> Iterator[None]:
    """Copies the messages ``uids`` of ``folder``, yields after each."""
    status, _ = source.select(quoted(folder.name), readonly=True)  # EXAMINE
    if status != "OK":
        return
    for start in range(0, len(uids), BATCH):
        batch = b",".join(uids[start : start + BATCH]).decode()
        status, data = source.uid(
            "FETCH", batch, "(UID FLAGS INTERNALDATE BODY.PEEK[])"
        )
        if status != "OK":
            sys.exit("clone: a FETCH failed")
        for items, message in fetched(data):
            flags = re.search(rb"FLAGS \(([^)]*)\)", items)
            when = re.search(rb'INTERNALDATE ("[^"]+")', items)
            kept = [
                f for f in KEPT_FLAGS if flags and f.encode() in flags.group(1).split()
            ]
            status, _ = copy.append(
                quoted(folder.path),
                f"({' '.join(kept)})" if kept else None,
                when.group(1).decode() if when else None,
                message,
            )
            if status != "OK":
                sys.exit("clone: an APPEND to the copy failed")
            yield


def make_folders(copy: imaplib.IMAP4, folders: list[Folder]) -> None:
    existing = {name for _, _, name in listed(copy)}
    for folder in folders:
        parts = folder.path.split("/")
        for depth in range(1, len(parts) + 1):
            path = "/".join(parts[:depth])
            if path not in existing and path.upper() != "INBOX":
                copy.create(quoted(path))
                existing.add(path)


def copy_mail(password: str, days: int) -> None:
    since = date.today() - timedelta(days=days)
    source = open_source()
    copy = open_copy(password)
    try:
        sent = next((n for f, _, n in listed(copy) if "\\sent" in f), "Sent Items")
        folders = source_folders(source, sent)
        make_folders(copy, folders)
        found = [(folder, found_uids(source, folder, since)) for folder in folders]
        for number, (_, uids) in enumerate(found, 1):
            print(f"clone: folder {number} of {len(found)}: {len(uids)} messages")
        total, done, started = sum(len(u) for _, u in found), 0, time.monotonic()
        print(f"clone: {total} messages of the last {days} days to copy")
        for folder, uids in found:
            for _ in copy_folder(source, copy, folder, uids):
                done += 1
                if done % EVERY == 0 or done == total:
                    print(progress(done, total, time.monotonic() - started))
        print(f"clone: {done} messages of the last {days} days copied")
    finally:
        for imap in (source, copy):
            try:
                imap.logout()
            except (imaplib.IMAP4.error, OSError):
                # A connection that broke needs no logout: the copy is done
                # or has failed already, and that is what counts.
                continue


def jmap(*calls: list) -> list:
    """A request to Stalwart's JMAP as the administrator of the setup. A
    refusal ends the script."""
    found = admin_jmap(*calls)
    for name, result, _ in found:
        if name == "error" or result.get("notCreated") or result.get("notDestroyed"):
            sys.exit(f"clone: Stalwart refused {name}: {json.dumps(result)[:400]}")
    return found


def stalwart_account() -> str | None:
    ((_, result, _),) = jmap(["x:Account/get", {"ids": None}, "a"])
    return next((a["id"] for a in result["list"] if a.get("name") == NAME), None)


def make_stalwart_account(password: str) -> None:
    if stalwart_account():
        sys.exit(f"clone: Stalwart has the account {NAME} already, run --remove first")
    ((_, result, _),) = jmap(["x:Domain/get", {"ids": None}, "d"])
    domain = next(d["id"] for d in result["list"] if d["name"] == DOMAIN)
    account = {
        "@type": "User",
        "name": NAME,
        "domainId": domain,
        "description": "a copy of a mailbox for a run of the agents",
        "credentials": {"0": {"@type": "Password", "secret": password}},
        "roles": {"@type": "User"},
        "permissions": {"@type": "Inherit"},
        "quotas": {},
        "aliases": {},
    }
    jmap(["x:Account/set", {"create": {NAME: account}}, "a"])


class Admin:
    """The administrator of the setup's service, through a token of one day
    made in the UI and revoked again when it closes."""

    def __enter__(self) -> SyncMailboxClient:
        password = (
            (SECRETS / "service-admin").read_text("utf-8").strip().partition(":")[2]
        )
        with httpx.Client(
            base_url=SERVICE, timeout=60, follow_redirects=True
        ) as browser:
            ui_sign_in(browser, "admin", password)
            token = ui_token(browser, "clone", days=1)
        self.client = SyncMailboxClient(base_url=SERVICE, token=token, allow_http=True)
        return self.client

    def __exit__(self, *_: object) -> None:
        me = self.client.get_me()
        for made in self.client.list_tokens(me.user_id):
            if made.name == "clone":
                self.client.revoke_token(me.user_id, made.id)
        self.client.close()


def connect(password: str) -> None:
    """The copy in the service, its user and the settings of the agents."""
    with Admin() as admin:
        account = admin.create_account(
            "imap",
            ADDRESS,
            display_name="A copy of a mailbox",
            settings={
                "host": "mail.agents.test",
                "port": 993,
                "security": "tls",
                "smtp_host": "mail.agents.test",
                "smtp_port": 465,
                "smtp_security": "tls",
            },
            credentials={"password": password},
        )
        # Written at once, so --remove finds the account if the user fails.
        MADE.write_text(json.dumps({"account": account.id}), "utf-8")
        user = made_user(admin, [account.id], RIGHTS, name=NAME)
    MADE.write_text(json.dumps({"account": account.id, "user": user.user_id}), "utf-8")
    shared = read_env_file(SECRETS / "agent.env")
    lines = [
        "# Made by live/mailbox-agents/clone.py: a copy of real mail.",
        f"MAILBOX_AGENTS_SERVICE_URL={SERVICE}",
        f"MAILBOX_AGENTS_SERVICE_TOKEN={user.token}",
        f"MAILBOX_AGENTS_ACCOUNTS={account.id}",
        "MAILBOX_AGENTS_STAGE=shadow",
        f"MAILBOX_AGENTS_DATA_DIR={CLONE / 'data'}",
        *(f"{key}={shared[key]}" for key in SHARED if key in shared),
        "",
    ]
    SETTINGS.write_text("\n".join(lines), encoding="utf-8")
    (CLONE / "data").mkdir(exist_ok=True)


def gone(delete: Callable[[str], None], made_id: str) -> None:
    """``delete`` of ``made_id``, which may be gone already."""
    try:
        delete(made_id)
    except ApiError as exc:
        if exc.status != 404:
            raise


def wait_for(url: str, seconds: float = 120) -> None:
    """Until ``url`` answers: the setup's containers start after a while."""
    end = time.monotonic() + seconds
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5):
                return
        except (OSError, urllib.error.URLError):
            if time.monotonic() > end:
                sys.exit(f"clone: {url} does not answer, is the live setup up?")
            time.sleep(2)


def remove() -> None:
    wait_for(f"{SERVICE}/health")
    wait_for(f"{STALWART}/jmap/session")
    if MADE.is_file():
        made = json.loads(MADE.read_text("utf-8"))
        with Admin() as admin:
            if "user" in made:
                gone(admin.delete_user, made["user"])
            gone(admin.delete_account, made["account"])
        print("clone: the user and the account deleted in the service")
    found = stalwart_account()
    if found:
        jmap(["x:Account/set", {"destroy": [found]}, "a"])
        print("clone: the account deleted in Stalwart")
    if CLONE.exists():
        shutil.rmtree(CLONE)
        print(f"clone: {CLONE.relative_to(LIVE)} deleted")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--days", type=int, default=30, help="the days of mail, 30 by default"
    )
    parser.add_argument("--remove", action="store_true", help="delete the copy")
    args = parser.parse_args()
    if args.remove:
        remove()
        return
    if args.days < 1:
        sys.exit("clone: --days is 1 or more")
    if SETTINGS.exists():
        sys.exit("clone: a copy exists already, run --remove first")
    wait_for(f"{SERVICE}/health")
    wait_for(f"{STALWART}/jmap/session")
    password = secrets.token_urlsafe(24)
    make_stalwart_account(password)
    copy_mail(password, args.days)
    connect(password)
    print(f"clone: the settings of the agents in {SETTINGS.relative_to(LIVE)}")


if __name__ == "__main__":
    main()
