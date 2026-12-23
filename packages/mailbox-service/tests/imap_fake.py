"""A stand-in for ``imapclient.IMAPClient``: the same calls, answered from
memory, in the shapes IMAPClient hands out.

Messages are real RFC 822 bytes, so the real parser reads them. Only the
network is missing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import default
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

from imapclient.exceptions import LoginError

from .imap_fake_folders import FakeFolder, FolderCommands
from .imap_fake_structure import structure


def make_message(
    subject: str,
    *,
    sender: str = "Alice Example <alice@example.com>",
    to: str = "me@example.com",
    date: datetime | None = None,
    text: str = "Hello",
    html: str | None = None,
    attachments: list[tuple[str, str, bytes]] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    msg["Message-ID"] = f"<{abs(hash(subject))}@example.com>"
    if date is not None:
        msg["Date"] = format_datetime(date)
    for name, value in (extra_headers or {}).items():
        msg[name] = value
    msg.set_content(text)
    if html is not None:
        msg.add_alternative(html, subtype="html")
    for filename, content_type, data in attachments or []:
        maintype, subtype = content_type.split("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg.as_bytes()


class FakeMailBox(FolderCommands):
    """One fake server, shared by every session of a test.

    ``calls`` records what the client asked, e.g. ``("select", "INBOX",
    True)`` or ``("fetch", ("3", "1"), "header")``.
    """

    def __init__(self, password: str = "secret") -> None:
        self.password = password
        # Raised by the next login, wrapped as imapclient wraps it.
        self.login_failure: Exception | None = None
        self.delimiter = "/"
        self.folders: dict[str, FakeFolder] = {"INBOX": FakeFolder()}
        self.selected = "INBOX"
        self.calls: list[tuple[Any, ...]] = []
        self.logins = 0
        # Raised one by one by the next searches. None: that search passes.
        self.failures: list[Exception | None] = []
        # IDLE answers, one list of parsed responses per idle_check.
        self.idle_script: list[list[tuple[Any, ...]]] = []
        self.announced = ["IMAP4REV1", "ID", "IDLE", "UIDPLUS", "MOVE"]
        # Folder names a mail client would show. Servers often leave the
        # inbox out: clients show it anyway.
        self.subscribed: set[str] = set()
        # Whether RENAME moves the subscription along and SUBSCRIBE refuses
        # a name already subscribed, as Stalwart does.
        self.moves_subscriptions = False
        # The personal namespace (NAMESPACE), e.g. "INBOX." on some servers.
        self.namespace_prefix = ""
        # What SELECT reports as PERMANENTFLAGS. "\*": any keyword. None:
        # the server sends no such code.
        self.permanent_flags: list[str] | None = [
            "\\Answered",
            "\\Flagged",
            "\\Deleted",
            "\\Seen",
            "\\*",
        ]
        self.writable = False
        # Whether MOVE and COPY report the new UID (UIDPLUS).
        self.copyuid = True
        self.append_failure: Exception | None = None
        # CONDSTORE: one sequence across the mailbox. Only answered when
        # "CONDSTORE" is announced.
        self.modseq = 0
        # INTERNALDATE by folder and UID, where it is not the Date header.
        self.arrivals: dict[tuple[str, int], datetime] = {}
        # imaplib's store of response codes, which IMAPClient keeps in _imap.
        self._imap = SimpleNamespace(untagged_responses={})

    # the factory signature ImapSession expects
    def __call__(self, server: Any, timeout: float) -> FakeMailBox:
        self.calls.append(("connect", server.host, server.port, server.security))
        return self

    # --- test helpers ---------------------------------------------------------------

    def add(
        self, folder: str, uid: int, raw: bytes, flags: tuple[str, ...] = ()
    ) -> None:
        target = self.folders.setdefault(folder, FakeFolder())
        target.messages[uid] = (raw, flags)
        target.highest_uid = max(target.highest_uid, uid)
        self._touch(target, uid)

    def other_client_flags(self, folder: str, uid: int, flags: tuple[str, ...]) -> None:
        """Another client sets the flags of a message."""
        target = self.folders[folder]
        raw, _ = target.messages[uid]
        target.messages[uid] = (raw, flags)
        self._touch(target, uid)

    def _touch(self, folder: FakeFolder, uid: int) -> None:
        self.modseq += 1
        folder.modseqs[uid] = self.modseq
        folder.highest_modseq = self.modseq

    def other_client_moves(
        self, source: str, uid: int, target: str, new_uid: int
    ) -> None:
        """Another client moves a message."""
        entry = self.folders[source].messages.pop(uid)
        self.add(target, new_uid, *entry)

    def lose_the_reply(self, command: str) -> None:
        """The server does ``command`` once, then the connection drops
        before its answer arrives."""
        real = getattr(self, command)

        def done_then_dropped(*args: object) -> object:
            real(*args)
            setattr(self, command, real)
            raise OSError("connection reset")

        setattr(self, command, done_then_dropped)

    # --- IMAPClient ---------------------------------------------------------------

    def capabilities(self) -> tuple[bytes, ...]:
        return tuple(c.encode() for c in self.announced)

    def id_(self, parameters: dict[str, str]) -> dict[bytes, bytes]:
        self.calls.append(("id", parameters))
        return {}

    def login(self, username: str, password: str) -> bytes:
        self.calls.append(("login", username))
        password.encode("ascii")  # imaplib writes the command in ASCII
        if self.login_failure is not None:
            failure, self.login_failure = self.login_failure, None
            try:
                raise failure
            except Exception as exc:
                raise LoginError(str(exc))  # noqa: B904 - as imapclient does
        if password != self.password:
            raise LoginError("b'[AUTHENTICATIONFAILED] Authentication failed.'")
        self.logins += 1
        return b"Logged in"

    def plain_login(self, identity: str, password: str) -> bytes:
        self.calls.append(("plain", identity))
        if password != self.password:
            raise LoginError("b'[AUTHENTICATIONFAILED] Authentication failed.'")
        self.logins += 1
        return b"Logged in"

    def oauth2_login(self, username: str, token: str) -> bytes:
        self.calls.append(("xoauth2", username))
        if token != self.password:
            raise LoginError("b'invalid token'")
        self.logins += 1
        return b"Logged in"

    def logout(self) -> bytes:
        self.calls.append(("logout",))
        return b"Logging out"

    def append(
        self, folder: str, msg: bytes, flags: Any = (), msg_time: Any = None
    ) -> bytes:
        """Stores the message and reports APPENDUID like a server with UIDPLUS
        (``copyuid`` False: none), or fails with ``append_failure``."""
        self.calls.append(("append", folder, tuple(flags)))
        if self.append_failure is not None:
            raise self.append_failure
        uid = self.folders[folder].uidnext
        self.add(folder, uid, msg.replace(b"\r\n", b"\n"), tuple(flags))
        if not self.copyuid:
            return b"Append completed"
        return f"[APPENDUID {self.folders[folder].uidvalidity} {uid}] Done".encode()

    def add_flags(
        self, uids: list[int], flags: list[str], silent: bool = False
    ) -> None:
        self._store("+", uids, flags)

    def remove_flags(
        self, uids: list[int], flags: list[str], silent: bool = False
    ) -> None:
        self._store("-", uids, flags)

    def move(self, uids: list[int], target: str) -> bytes:
        self.calls.append(("move", tuple(uids), target))
        return self._copy(uids, target, remove=True, report="untagged")

    def copy(self, uids: list[int], target: str) -> bytes:
        self.calls.append(("copy", tuple(uids), target))
        return self._copy(uids, target, remove=False, report="tagged")

    def uid_expunge(self, uids: list[int]) -> None:
        self.calls.append(("expunge", tuple(uids)))
        folder = self.folders[self.selected]
        for uid in uids:
            if "\\Deleted" in folder.messages.get(uid, (b"", ()))[1]:
                del folder.messages[uid]

    def _copy(self, uids: list[int], target: str, remove: bool, report: str) -> bytes:
        """Like a server with UIDPLUS: MOVE reports COPYUID in an untagged
        response, COPY in the tagged one. ``copyuid`` False reports none."""
        assert self.writable, "moving needs the folder selected read-write"
        source = self.folders[self.selected]
        new = []
        for uid in uids:
            new_uid = self.folders[target].uidnext
            raw, flags = source.messages[uid]
            self.add(target, new_uid, raw, flags)
            if remove:
                del source.messages[uid]
            new.append(new_uid)
        code = (
            f"{self.folders[target].uidvalidity} "
            f"{','.join(map(str, uids))} {','.join(map(str, new))}"
        ).encode()
        if not self.copyuid:
            return b"Done"
        if report == "untagged":
            self._imap.untagged_responses.setdefault("COPYUID", []).append(code)
            return b"Move completed"
        return b"[COPYUID " + code + b"] Copy completed"

    def _store(self, sign: str, uids: list[int], flags: list[str]) -> None:
        assert self.writable, "STORE needs the folder selected read-write"
        self.calls.append(("store", sign, tuple(uids), tuple(flags)))
        folder = self.folders[self.selected]
        for uid in uids:
            raw, current = folder.messages[uid]
            if sign == "+":
                changed = tuple(dict.fromkeys((*current, *flags)))
            else:
                gone = {f.lower() for f in flags}
                changed = tuple(f for f in current if f.lower() not in gone)
            folder.messages[uid] = (raw, changed)
            self._touch(folder, uid)

    def search(self, criteria: Any, charset: str | None = None) -> list[int]:
        """SEARCH with the keys the adapter uses, compared the way servers
        do: case-insensitive substrings, dates by day."""
        if self.failures:
            failure = self.failures.pop(0)
            if failure is not None:
                raise failure
        words = [criteria] if isinstance(criteria, str) else list(criteria)
        for word in words if charset is None else []:
            # Without a charset imapclient sends the criteria as ASCII.
            str(word).encode("ascii")
        self.calls.append(("search", tuple(words), charset))
        found = []
        for uid, (raw, flags) in self.folders[self.selected].messages.items():
            if _matches(words, raw, flags, uid):
                found.append(uid)
        return found

    def fetch(
        self,
        uids: list[int] | str,
        items: list[str],
        modifiers: list[str] | None = None,
    ) -> dict[int, dict[bytes, Any]]:
        if modifiers:
            return self._changed_since(uids, items, modifiers)
        assert not isinstance(uids, str)
        kind = _kind(items)
        self.calls.append(("fetch", tuple(str(u) for u in uids), kind))
        folder = self.folders[self.selected]
        found: dict[int, dict[bytes, Any]] = {}
        for number, uid in enumerate(int(u) for u in uids):
            entry = folder.messages.get(uid)
            if entry is None:
                continue
            raw, flags = entry
            head = raw.split(b"\n\n", 1)[0] + b"\n\n"
            data: dict[bytes, Any] = {b"SEQ": number + 1}
            if "FLAGS" in items:
                data[b"FLAGS"] = tuple(f.encode() for f in flags)
            if "BODYSTRUCTURE" in items:
                data[b"BODYSTRUCTURE"] = structure(raw)
            if "INTERNALDATE" in items:
                arrived = self.arrivals.get((self.selected, uid))
                data[b"INTERNALDATE"] = _local(arrived or _received(head))
            if kind == "message-id":
                [asked] = [i for i in items if "HEADER.FIELDS" in i]
                names = asked.split("(", 1)[1].rstrip(")]").split()
                key = asked.replace("BODY.PEEK[", "BODY[").encode()
                data[key] = _fields_block(head, names)
            elif kind == "header":
                data[b"BODY[HEADER]<0>"] = head[: _partial(items, "BODY.PEEK[HEADER]")]
            elif kind == "full":
                data[b"BODY[]<0>"] = raw[: _partial(items, "BODY.PEEK[]")]
            found[uid] = data
        return found

    def _changed_since(
        self, uids: list[int] | str, items: list[str], modifiers: list[str]
    ) -> dict[int, dict[bytes, Any]]:
        """FETCH uids (FLAGS) (CHANGEDSINCE n), as CONDSTORE answers it."""
        assert "CONDSTORE" in self.announced, "CHANGEDSINCE needs CONDSTORE"
        assert not isinstance(uids, str), "IMAPClient needs the UIDs listed"
        assert items == ["FLAGS"]
        [modifier] = modifiers
        name, since = modifier.split()
        assert name == "CHANGEDSINCE"
        self.calls.append(("changedsince", tuple(uids), int(since)))
        folder = self.folders[self.selected]
        return {
            uid: {b"FLAGS": tuple(f.encode() for f in folder.messages[uid][1])}
            for uid in uids
            if uid in folder.messages and folder.modseqs.get(uid, 0) > int(since)
        }

    def noop(self) -> tuple[bytes, list[Any]]:
        self.calls.append(("noop",))
        return b"NOOP completed", []

    def idle(self) -> None:
        self.calls.append(("idle", self.selected))

    def idle_check(self, timeout: float | None = None) -> list[tuple[Any, ...]]:
        return self.idle_script.pop(0) if self.idle_script else []

    def idle_done(self) -> tuple[bytes, list[Any]]:
        self.calls.append(("done",))
        return (b"Idle completed", [])


def filled_server() -> FakeMailBox:
    """Five messages and one with files in INBOX, beside Sent and an
    archive with a folder below it."""
    box = FakeMailBox()
    box.folders = {
        "INBOX": FakeFolder(uidvalidity=7),
        "Sent": FakeFolder(flags=("\\HasNoChildren", "\\Sent")),
        "Archive": FakeFolder(flags=("\\Noselect",)),
        "Archive/2026": FakeFolder(),
    }
    for uid in range(1, 6):
        box.add(
            "INBOX",
            uid,
            make_message(
                f"Invoice {uid}" if uid % 2 else f"Hello {uid}",
                date=datetime(2026, 9, uid, 10, 0, tzinfo=UTC),
            ),
            flags=("\\Seen",) if uid < 3 else (),
        )
    box.add(
        "INBOX",
        9,
        make_message(
            "With files",
            html="<p>Hello</p>",
            attachments=[("report.pdf", "application/pdf", b"%PDF-1.7 data")],
        ),
        flags=("\\Flagged",),
    )
    return box


def _fields_block(head: bytes, names: list[str]) -> bytes:
    """The headers named, with the lines folded into them, as a server
    answers ``BODY[HEADER.FIELDS (MESSAGE-ID ...)]``."""
    wanted = tuple(f"{name.lower()}:".encode() for name in names)
    block = b""
    inside = False
    for line in head.split(b"\n"):
        if not line[:1].isspace():
            inside = line.lower().startswith(wanted)
        if inside:
            block += line + b"\r\n"
    return block + b"\r\n"


def _text(word: Any) -> str:
    """A value of a SEARCH as text: the adapter sends it as a literal, the
    bytes of the search's charset."""
    return word.decode() if isinstance(word, bytes) else str(word)


def _matches(
    words: list[Any], raw: bytes, flags: tuple[str, ...], uid: int = 0
) -> bool:
    mail = BytesParser(policy=default).parsebytes(raw)
    position = 0
    negate = False
    while position < len(words):
        key = words[position]
        position += 1
        if key == "ALL":
            continue
        if key == "NOT":
            negate = True
            continue
        if key in ("TEXT", "FROM", "TO", "SUBJECT"):
            value = _text(words[position]).lower()
            position += 1
            source = {
                "TEXT": raw.decode(errors="replace"),
                "FROM": str(mail.get("From", "")),
                "TO": str(mail.get("To", "")),
                "SUBJECT": str(mail.get("Subject", "")),
            }[key]
            ok = value in source.lower()
        elif key == "HEADER":
            name, value = str(words[position]), _text(words[position + 1])
            position += 2
            if name.lower() == "message-id":
                ok = value.encode() in _fields_block(raw, ["Message-ID"])
            else:
                ok = value.lower() in str(mail.get(name, "")).lower()
        elif key == "UID":
            low, _, high = str(words[position]).partition(":")
            position += 1
            ok = int(low) <= uid and (high == "*" or uid <= int(high))
        elif key in ("SINCE", "BEFORE"):
            day = words[position]
            position += 1
            sent = mail["Date"].datetime.date() if mail["Date"] else None
            ok = sent is not None and (sent >= day if key == "SINCE" else sent < day)
        else:
            present = {
                "SEEN": "\\Seen",
                "UNSEEN": "\\Seen",
                "FLAGGED": "\\Flagged",
                "UNFLAGGED": "\\Flagged",
            }[key]
            ok = (present in flags) == (key in ("SEEN", "FLAGGED"))
        if ok == negate:
            return False
        negate = False
    return True


def _received(head: bytes) -> datetime:
    """When the fake server received a message: at its Date header, or at
    a fixed time without one, or with one no server could have received
    it at, a time UTC cannot write."""
    mail = BytesParser(policy=default).parsebytes(head)
    sent = mail["Date"].datetime if mail["Date"] else None
    fixed = datetime(2026, 1, 1, tzinfo=UTC)
    if sent is None:
        return fixed
    try:
        sent.astimezone(UTC)
    except OverflowError:
        return fixed
    return sent


def _local(when: datetime) -> datetime:
    """INTERNALDATE as the service's client answers it: in the zone the
    server wrote, here that of the local clock."""
    return when.astimezone()


def _kind(items: list[str]) -> str:
    """What a FETCH reads, as the calls record it. A read never sets
    \\Seen."""
    for item in items:
        reads = item.startswith(("BODY[", "BODY."))
        assert not reads or "PEEK" in item, "a read must never set \\Seen"
    if any("MESSAGE-ID" in i for i in items):
        return "message-id"
    if any(i.startswith("BODY.PEEK[HEADER]") for i in items):
        return "header"
    if any(i.startswith("BODY.PEEK[]") for i in items):
        return "full"
    return "dates"


def _partial(items: list[str], section: str) -> int:
    """The length a partial fetch ``<section><0.n>`` asks for. Every read
    is partial, so no message is fetched without a limit."""
    [item] = [i for i in items if i.startswith(section)]
    start, length = item.removeprefix(section).strip("<>").split(".")
    assert start == "0", item
    return int(length)
