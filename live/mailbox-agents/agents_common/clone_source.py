"""Where a copy of ``clone.py`` comes from, whatever reads it: a source
lists its folders, the messages of a folder since a day, and gives a
message as it came. Two read one: ``clone_service`` an account of a
mailbox service through its REST API, ``clone_imap`` a mailbox over IMAP
directly. Which folders a copy takes and where each goes in the copy is
the same for both."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from types import TracebackType

# The roles whose folders stay out, with the folders below them, unless
# a folder is chosen by name. ``all`` holds the mail of the other folders
# once more, ``flagged`` and ``important`` are views of a provider over
# them, ``outbox`` holds mail not yet sent.
LEFT_OUT = frozenset(
    {"trash", "junk", "drafts", "archive", "all", "flagged", "important", "outbox"}
)


class RefusedError(Exception):
    """The source refused for good: no access, or a token that may do more
    than read."""


@dataclass(frozen=True)
class SourceFolder:
    """A folder of the source: its id, its path of names from the top, its
    role, how many messages it holds where the source says."""

    id: str
    path: str
    role: str | None
    total: int | None


@dataclass(frozen=True)
class Found:
    """A message of the source to copy: its folder, its id, when it came,
    and the flags of IMAP it keeps."""

    folder: SourceFolder
    id: str
    received: float | None
    flags: tuple[str, ...]


class Source(ABC):
    """A source opened for reading: one connection, closed by ``with``.
    ``kind`` names it in the copy's notes, as a copy keeps the source it
    began with: the ids of its record are those of that source."""

    kind: str

    @abstractmethod
    def folders(self) -> list[SourceFolder]:
        """Every folder of the source, by its path."""

    @abstractmethod
    def messages(self, folder: SourceFolder, since: date | None) -> Iterator[Found]:
        """The messages of ``folder`` received since ``since``, or all."""

    @abstractmethod
    def raw(self, found: Found) -> bytes | None:
        """The message as it came, None where the source cannot give it."""

    @abstractmethod
    def close(self) -> None:
        """Ends the connection."""

    def __enter__(self) -> Source:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()


def under(path: str, chosen: Iterable[str]) -> bool:
    """Whether ``path`` is one of ``chosen`` or lies below one, the case
    of the names aside."""
    path = path.lower()
    return any(path == c.lower() or path.startswith(c.lower() + "/") for c in chosen)


def chosen_folders(
    folders: list[SourceFolder], only: list[str], skip: list[str]
) -> list[SourceFolder]:
    """The folders a copy takes. Without ``only``: the inbox, sent mail and
    every folder without a role, but none at or below a folder of a role
    left out. With ``only``: the folders named and those below them. A
    folder at or below one of ``skip`` stays out either way."""
    if only:
        taken = [f for f in folders if under(f.path, only)]
    else:
        out = [f.path for f in folders if f.role in LEFT_OUT]
        taken = [
            f
            for f in folders
            if f.role in (None, "inbox", "sent") and not under(f.path, out)
        ]
    return [f for f in taken if not under(f.path, skip)]


def copy_path(folder: SourceFolder, sent: str) -> str:
    """Where ``folder`` lies in the copy: the inbox as ``INBOX``, sent mail
    in the copy's folder ``sent``, the others under their path."""
    if folder.role == "inbox":
        return "INBOX"
    if folder.role == "sent":
        return sent
    return folder.path
