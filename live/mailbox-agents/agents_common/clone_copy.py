"""The copy of ``clone.py`` itself: the folders made in the copy, the
messages of the source appended there over one connection or several at
once, each copied message recorded, so a later run takes only what is
missing, and the progress in counts."""

from __future__ import annotations

import imaplib
import sys
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue

from .clone_imap import decoded, encoded, listed, quoted
from .clone_source import Found, Source

EVERY = 100  # messages between two lines of progress
# Refusals of the copy in a row after which a run stops: a copy that
# refuses everything, such as one whose disk is full, is not read on.
REFUSED_IN_A_ROW = 20
FALLBACK_SENT = "Sent Items"


def sent_folder(imap: imaplib.IMAP4) -> str:
    """The copy's folder of sent mail."""
    sent = (decoded(e.name) for e in listed(imap) if "\\sent" in e.flags)
    return next(sent, FALLBACK_SENT)


def make_folders(imap: imaplib.IMAP4, paths: Iterable[str]) -> None:
    """Every folder of ``paths`` in the copy, with those above it."""
    existing = {decoded(entry.name) for entry in listed(imap)}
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
    """How far a copy is: of ``total``, the messages copied, those the
    source could not give and those the copy refused."""

    total: int
    copied: int = 0
    missed: int = 0
    refused: int = 0
    in_a_row: int = 0
    started: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def one(self, copied: bool) -> None:
        with self.lock:
            if copied:
                self.copied += 1
                self.in_a_row = 0
            else:
                self.missed += 1
            self._shown()

    def refuse(self) -> bool:
        """Counts a message the copy refused, and answers whether the copy
        refused :data:`REFUSED_IN_A_ROW` in a row."""
        with self.lock:
            self.refused += 1
            self.in_a_row += 1
            self._shown()
            return self.in_a_row >= REFUSED_IN_A_ROW

    def _shown(self) -> None:
        done = self.copied + self.missed + self.refused
        if done % EVERY == 0 or done == self.total:
            print(progress(done, self.total, time.monotonic() - self.started))


def append(imap: imaplib.IMAP4, path: str, found: Found, message: bytes) -> bool:
    """``message`` into the copy's folder ``path``, with its date and
    flags. False where the copy answered ``NO``, as for a message over its
    size limit. A broken connection raises."""
    flags = f"({' '.join(found.flags)})" if found.flags else None
    when = imaplib.Time2Internaldate(found.received) if found.received else None
    status, _ = imap.append(quoted(encoded(path)), flags, when, message)
    return status == "OK"


def copy_one(
    reader: Source,
    imap: imaplib.IMAP4,
    item: tuple[Found, str],
    record: Record,
    counts: Counts,
) -> None:
    """One message of the source into its folder of the copy, recorded once
    the copy holds it, and counted however it went."""
    found, path = item
    message = reader.raw(found)
    if message is None:
        counts.one(False)
    elif append(imap, path, found, message):
        record.add(found)
        counts.one(True)
    elif counts.refuse():
        raise RuntimeError(f"the copy refused {REFUSED_IN_A_ROW} messages in a row")


def copy_all(
    todo: list[tuple[Found, str]],
    *,
    source: Callable[[], Source],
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
        reader = source()
        imap = target()
        try:
            while not stop.is_set():
                try:
                    found, path = queue.get_nowait()
                except Empty:
                    return
                copy_one(reader, imap, (found, path), record, counts)
        except BaseException:
            stop.set()
            raise
        finally:
            reader.close()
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
