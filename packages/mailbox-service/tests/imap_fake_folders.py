"""The folders of the fake IMAP server: one folder's state, and the folder
commands of ``imapclient.IMAPClient`` that ``imap_fake.FakeMailBox`` answers.
"""

from __future__ import annotations

import imaplib
import re
import time
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

# What a server that takes any keyword reports as PERMANENTFLAGS.
EVERY_FLAG = ("\\Answered", "\\Flagged", "\\Deleted", "\\Seen", "\\*")


@dataclass
class FakeFolder:
    flags: tuple[str, ...] = ()
    uidvalidity: int = 1
    messages: dict[int, tuple[bytes, tuple[str, ...]]] = field(default_factory=dict)
    # Like a real server, UIDNEXT never goes down, even when messages leave.
    highest_uid: int = 0
    # CONDSTORE: the modification sequence of each message's last change,
    # and the highest of the folder, which never goes down either.
    modseqs: dict[int, int] = field(default_factory=dict)
    highest_modseq: int = 0
    # What SELECT reports as PERMANENTFLAGS here, where it differs from
    # the server's ``permanent_flags``.
    permanent_flags: list[str] | None = None

    @property
    def uidnext(self) -> int:
        self.highest_uid = max(self.highest_uid, *self.messages, 0)
        return self.highest_uid + 1


class FolderCommands:
    """LIST, LSUB, NAMESPACE, CREATE, RENAME, DELETE, SUBSCRIBE, SELECT and
    STATUS. ``FakeMailBox`` sets the state they work on."""

    calls: list[tuple[Any, ...]]
    folders: dict[str, FakeFolder]
    delimiter: str
    selected: str
    subscribed: set[str]
    moves_subscriptions: bool
    namespace_prefix: str
    permanent_flags: list[str] | None
    writable: bool
    announced: list[str]

    def list_folders(self) -> list[tuple[tuple[bytes, ...], bytes, str]]:
        return [
            (tuple(f.encode() for f in folder.flags), self.delimiter.encode(), name)
            for name, folder in self.folders.items()
        ]

    def namespace(self) -> SimpleNamespace:
        return SimpleNamespace(personal=((self.namespace_prefix, self.delimiter),))

    def folder_exists(self, name: str) -> bool:
        return name in self.folders

    def create_folder(self, name: str) -> bytes:
        self.calls.append(("create", name))
        if name in self.folders:
            raise imaplib.IMAP4.error("create failed: exists")
        self.folders[name] = FakeFolder()
        return b"Create completed"

    def rename_folder(self, old: str, new: str) -> bytes:
        """Renames the folder and every folder below it, like a server."""
        self.calls.append(("rename", old, new))
        for name in [
            n for n in self.folders if n == old or n.startswith(old + self.delimiter)
        ]:
            self.folders[new + name[len(old) :]] = self.folders.pop(name)
            if self.moves_subscriptions and name in self.subscribed:
                self.subscribed.discard(name)
                self.subscribed.add(new + name[len(old) :])
        return b"Rename completed"

    def delete_folder(self, name: str) -> bytes:
        self.calls.append(("delete", name))
        del self.folders[name]
        return b"Delete completed"

    def subscribe_folder(self, name: str) -> None:
        if self.moves_subscriptions and name in self.subscribed:
            raise imaplib.IMAP4.error(
                "subscribe failed: Mailbox is already subscribed."
            )
        self.subscribed.add(name)

    def unsubscribe_folder(self, name: str) -> None:
        if name not in self.subscribed:
            raise imaplib.IMAP4.error("unsubscribe failed: not subscribed")
        self.subscribed.discard(name)

    def list_sub_folders(
        self, directory: str = "", pattern: str = "*"
    ) -> list[tuple[tuple[bytes, ...], bytes, str]]:
        """Every subscription that matches, like a server also of a folder
        that is gone. ``*`` stands for any characters."""
        self.calls.append(("lsub",))
        matches = re.compile(
            ".*".join(re.escape(part) for part in (directory + pattern).split("*"))
        ).fullmatch
        return [
            (self._flags_of(name), self.delimiter.encode(), name)
            for name in sorted(self.subscribed)
            if matches(name)
        ]

    def _flags_of(self, name: str) -> tuple[bytes, ...]:
        folder = self.folders.get(name)
        return tuple(f.encode() for f in folder.flags) if folder else (b"\\Noselect",)

    def select_folder(self, name: str, readonly: bool = False) -> dict[bytes, Any]:
        self.calls.append(("select", name, readonly))
        if name not in self.folders:
            raise imaplib.IMAP4.error("select failed: no such folder")
        self.selected = name
        folder = self.folders[name]
        answer: dict[bytes, Any] = {
            b"UIDVALIDITY": folder.uidvalidity,
            b"UIDNEXT": folder.uidnext,
            b"EXISTS": len(folder.messages),
        }
        permanent = (
            self.permanent_flags
            if folder.permanent_flags is None
            else folder.permanent_flags
        )
        if permanent is not None:
            answer[b"PERMANENTFLAGS"] = tuple(f.encode() for f in permanent)
        answer[b"READ-ONLY" if readonly else b"READ-WRITE"] = True
        self.writable = not readonly
        return answer

    def folder_status(self, name: str, what: list[str]) -> dict[bytes, int]:
        self.calls.append(("status", name, tuple(what)))
        folder = self.folders[name]
        values = {
            "UIDVALIDITY": folder.uidvalidity,
            "UIDNEXT": folder.uidnext,
            "MESSAGES": len(folder.messages),
        }
        if "CONDSTORE" in self.announced:
            values["HIGHESTMODSEQ"] = folder.highest_modseq
        return {k.encode(): v for k, v in values.items() if k in what}


class IdleCommands:
    """The commands of a connection that waits for changes."""

    calls: list[tuple[Any, ...]]
    selected: str
    idle_script: list[list[tuple[Any, ...]]]

    def noop(self) -> tuple[bytes, list[Any]]:
        self.calls.append(("noop",))
        return b"NOOP completed", []

    def idle(self) -> None:
        self.calls.append(("idle", self.selected))

    def idle_check(self, timeout: float | None = None) -> list[tuple[Any, ...]]:
        if self.idle_script:
            return self.idle_script.pop(0)
        # A live connection waits: one that answers at once is gone.
        time.sleep(min(timeout or 0.0, 0.06))
        return []

    def idle_done(self) -> tuple[bytes, list[Any]]:
        self.calls.append(("done",))
        return (b"Idle completed", [])
