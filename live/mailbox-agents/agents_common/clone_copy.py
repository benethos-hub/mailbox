"""The copy of ``clone.py`` itself: the folders made in the copy, the
messages of the source appended there over one connection or several at
once, each copied message recorded, so a later run takes only what is
missing, and the progress in counts."""

from __future__ import annotations

import base64
import imaplib
import re
import sys
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue

from benethos_mailbox_client import SyncMailboxClient

from .clone_source import Found, raw

EVERY = 100  # messages between two lines of progress
FALLBACK_SENT = "Sent Items"


def decoded(name: str) -> str:
    """A folder name of IMAP, modified UTF-7 (RFC 3501 5.1.3), as text."""

    def one(found: re.Match[str]) -> str:
        part = found.group(1)
        if not part:
            return "&"
        padded = part.replace(",", "/") + "=" * (-len(part) % 4)
        return base64.b64decode(padded).decode("utf-16-be")

    return re.sub(r"&([^-]*)-", one, name)


def encoded(text: str) -> str:
    """``text`` as a folder name of IMAP, in modified UTF-7."""
    out: list[str] = []
    wide: list[str] = []

    def flush() -> None:
        if wide:
            packed = base64.b64encode("".join(wide).encode("utf-16-be")).decode()
            out.append("&" + packed.rstrip("=").replace("/", ",") + "-")
            wide.clear()

    for char in text:
        if " " <= char <= "~":
            flush()
            out.append("&-" if char == "&" else char)
        else:
            wide.append(char)
    flush()
    return "".join(out)


def quoted(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def listed(imap: imaplib.IMAP4) -> list[tuple[set[str], str]]:
    """The folders LIST names in the copy: their flags in lower case and
    the name as text."""
    status, lines = imap.list()
    if status != "OK":
        sys.exit("clone: LIST failed in the copy")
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
        if not name:
            name = parsed.group(3).strip()
            if name.startswith('"'):
                name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        flags = {flag.lower() for flag in parsed.group(1).split()}
        found.append((flags, decoded(name)))
    return found


def sent_folder(imap: imaplib.IMAP4) -> str:
    """The copy's folder of sent mail."""
    return next((n for f, n in listed(imap) if "\\sent" in f), FALLBACK_SENT)


def make_folders(imap: imaplib.IMAP4, paths: Iterable[str]) -> None:
    """Every folder of ``paths`` in the copy, with those above it."""
    existing = {name for _, name in listed(imap)}
    for path in paths:
        parts = path.split("/")
        for depth in range(1, len(parts) + 1):
            name = "/".join(parts[:depth])
            if name not in existing and name.upper() != "INBOX":
                status, _ = imap.create(quoted(encoded(name)))
                if status != "OK":
                    sys.exit("clone: a folder could not be made in the copy")
                existing.add(name)


class Record:
    """The messages copied, a line each: the id of its folder in the source
    and its own. A line is written once the copy holds the message."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        lines = path.read_text("utf-8").splitlines() if path.is_file() else []
        self.done = set(lines)

    @staticmethod
    def key(found: Found) -> str:
        return f"{found.folder.id} {found.id}"

    def __contains__(self, found: Found) -> bool:
        return self.key(found) in self.done

    def add(self, found: Found) -> None:
        with self.lock:
            self.done.add(self.key(found))
            with self.path.open("a", encoding="utf-8") as file:
                file.write(self.key(found) + "\n")


def progress(done: int, total: int, seconds: float) -> str:
    """A line of how far the copy is: the share, the pace, the minutes left."""
    rate = done / max(seconds, 1e-9)
    return (
        f"clone: {done} of {total} messages, {100 * done // max(total, 1)} %,"
        f" {rate:.1f} a second, about {(total - done) / rate / 60:.0f} min left"
    )


@dataclass
class Counts:
    """How far a copy is: of ``total``, the messages copied and those the
    source could not give."""

    total: int
    copied: int = 0
    missed: int = 0
    started: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def one(self, copied: bool) -> None:
        with self.lock:
            if copied:
                self.copied += 1
            else:
                self.missed += 1
            done = self.copied + self.missed
            if done % EVERY == 0 or done == self.total:
                print(progress(done, self.total, time.monotonic() - self.started))


def append(imap: imaplib.IMAP4, path: str, found: Found, message: bytes) -> None:
    """``message`` into the copy's folder ``path``, with its date and flags."""
    flags = f"({' '.join(found.flags)})" if found.flags else None
    when = imaplib.Time2Internaldate(found.received) if found.received else None
    status, _ = imap.append(quoted(encoded(path)), flags, when, message)
    if status != "OK":
        raise RuntimeError("an APPEND to the copy failed")


def copy_all(
    todo: list[tuple[Found, str]],
    *,
    source: Callable[[], tuple[SyncMailboxClient, str]],
    target: Callable[[], imaplib.IMAP4],
    record: Record,
    connections: int,
) -> Counts:
    """Each message of ``todo`` into its folder of the copy, over
    ``connections`` connections to the source and to the copy at once."""
    queue: Queue[tuple[Found, str]] = Queue()
    for item in todo:
        queue.put(item)
    counts = Counts(len(todo))
    stop = threading.Event()

    def work() -> None:
        client, account_id = source()
        imap = target()
        try:
            while not stop.is_set():
                try:
                    found, path = queue.get_nowait()
                except Empty:
                    return
                message = raw(client, account_id, found)
                if message is not None:
                    append(imap, path, found, message)
                    record.add(found)
                counts.one(message is not None)
        except BaseException:
            stop.set()
            raise
        finally:
            client.close()
            try:
                imap.logout()
            except (imaplib.IMAP4.error, OSError):
                # A connection that broke needs no logout.
                pass

    with ThreadPoolExecutor(max_workers=connections) as pool:
        running = [pool.submit(work) for _ in range(connections)]
        try:
            for one in running:
                one.result()
        except BaseException:
            # A failure or a Ctrl+C: every connection stops after the
            # message it holds, and the record keeps how far they came.
            stop.set()
            raise
    return counts
