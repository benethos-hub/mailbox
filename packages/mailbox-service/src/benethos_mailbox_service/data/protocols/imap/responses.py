"""What an IMAP server answers, read: capabilities, flags, body sections,
response codes, UIDs. And its errors as this project's."""

from __future__ import annotations

import imaplib
import re
from collections.abc import Callable
from contextlib import AbstractContextManager, suppress
from datetime import datetime
from typing import Any

from imapclient.exceptions import ProtocolError

from ....errors import ProviderError, ProviderUnavailableError, Refusal
from ...mail import parse
from .. import transport
from ..transport import names, text


def translated() -> AbstractContextManager[None]:
    """IMAP's errors as this project's."""
    return transport.translated(
        (
            imaplib.IMAP4.abort,
            lambda exc: ProviderUnavailableError(
                f"the mail server dropped the connection: {exc}"
            ),
        ),
        # Its words quote what the server sent, a file name of a mail among
        # it.
        (ProtocolError, lambda exc: transport.unreadable()),
        (
            imaplib.IMAP4.error,
            lambda exc: ProviderError(
                f"the mail server answered with an error: {exc}",
                refusal=refusal_of(str(exc)),
            ),
        ),
    )


# A refusal as the library words it: "<command> failed: [CODE] text", the
# response code in brackets and optional (RFC 3501 7.1).
_REFUSED = re.compile(r"\b[a-z]+ failed: (?:\[(?P<code>[A-Za-z0-9-]+)[\] ])?")


def refusal_of(words: str) -> Refusal | None:
    """The server's refusal in an error of the library, None where the
    library itself failed."""
    found = _REFUSED.search(words)
    if found is None:
        return None
    return Refusal(found["code"].upper() if found["code"] else None)


def capabilities(client: Any) -> frozenset[str]:
    return names(client.capabilities())


def atom(value: Any) -> str:
    """An atom of a server as it wrote it. The library reads one of digits
    as a number and ``NIL`` as nothing, and both may be a keyword."""
    if value is None:
        return "NIL"
    return text(value) if isinstance(value, bytes) else str(value)


def flags(data: dict[bytes, Any]) -> tuple[str, ...]:
    return tuple(atom(flag) for flag in data.get(b"FLAGS", ()))


def received(data: dict[bytes, Any]) -> datetime | None:
    """INTERNALDATE: when the server received the message. The client
    keeps the zone the server wrote. A time without one counts as local
    time."""
    value = data.get(b"INTERNALDATE")
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo is not None else value.astimezone()


def structure(data: dict[bytes, Any]) -> tuple[parse.PartShape, ...] | None:
    """The parts BODYSTRUCTURE describes (RFC 3501 7.4.2), without what a
    message attached as a part holds. None where the server sent none, or
    one that lacks what every part has."""
    body = data.get(b"BODYSTRUCTURE")
    if not isinstance(body, tuple | list) or not body:
        return None
    found: list[parse.PartShape] = []
    try:
        _walk(body, found)
    except (IndexError, TypeError, ValueError):
        return None
    return tuple(found)


def _walk(body: Any, found: list[parse.PartShape]) -> None:
    if isinstance(body[0], list | tuple):
        # A multipart: its parts first, as IMAPClient lists them.
        for inner in body[0]:
            _walk(inner, found)
        return
    kind = f"{text(body[0])}/{text(body[1])}".lower()
    names = _pairs(body[2])
    # The fields beyond the basic ones: a text has its lines, a message
    # its envelope, its structure and its lines, then MD5, disposition.
    at = (
        8
        + (1 if kind.startswith("text/") else 0)
        + (3 if kind == "message/rfc822" else 0)
    )
    disposition = body[at] if len(body) > at else None
    how, more = ("", {})
    if isinstance(disposition, tuple | list) and disposition:
        how, more = text(disposition[0]).lower(), _pairs(disposition[1])
    named = [
        v for k, v in {**names, **more}.items() if k.startswith(("name", "filename"))
    ]
    found.append(
        parse.PartShape(
            content_type=kind,
            filename=named[0] if named else None,
            disposition=how,
            content_id=text(body[3]) if body[3] else None,
        )
    )


def _pairs(values: Any) -> dict[str, str]:
    """A parameter list of BODYSTRUCTURE, names in lower case."""
    if not isinstance(values, tuple | list):
        return {}
    flat = [text(v) for v in values]
    return {k.lower(): v for k, v in zip(flat[::2], flat[1::2], strict=False)}


def part(data: dict[bytes, Any], key: bytes) -> bytes:
    """A fetched body section. Servers may spell the key a little
    differently, so the start is enough."""
    for name, value in data.items():
        if isinstance(name, bytes) and name.startswith(key):
            return bytes(value or b"")
    return b""


def new_uids(reported: list[Any], asked: list[int]) -> dict[int, int]:
    """Old UID to new, from ``COPYUID <validity> <old set> <new set>``, for
    the UIDs ``asked`` for. A set of more UIDs than that, or one that is
    none, names nothing: the server is not believed, and the sets are not
    written out."""
    found: dict[int, int] = {}
    for item in reported:
        said = text(item) if isinstance(item, bytes | str) else ""
        match = re.search(r"(?:COPYUID )?\d+ ([\d:,]+) ([\d:,]+)", said)
        if match is None:
            continue
        old, new = (uid_set(match.group(n), len(asked)) for n in (1, 2))
        if len(old) == len(new):
            found.update(zip(old, new, strict=True))
    return {uid: found[uid] for uid in asked if uid in found}


def uid_set(value: str, most: int) -> list[int]:
    """``3:5,9`` to ``[3, 4, 5, 9]``, in the order given. Empty for a set of
    more than ``most``, counted before it is written out, and for one that
    cannot be read."""
    try:
        ends = [
            (int(first), int(last or first))
            for first, _, last in (piece.partition(":") for piece in value.split(","))
        ]
    except ValueError:
        return []
    if sum(abs(end - start) + 1 for start, end in ends) > most:
        return []
    uids: list[int] = []
    for start, end in ends:
        step = 1 if end >= start else -1
        uids += range(start, end + step, step)
    return uids


def with_code(client: Any, code: str, command: Callable[[], Any]) -> list[Any]:
    """Run a command and return the response code it produced, e.g. the
    ``[COPYUID ...]`` of a move, or else the command's own answer. imaplib
    files such codes in the client's untagged responses. Beside the
    connection ``session`` makes, this is the one place that reaches into
    it."""
    codes = client._imap.untagged_responses
    codes.pop(code, None)
    answer = command()
    found: list[Any] = codes.pop(code, None) or [answer]
    return found


def quietly(command: Callable[[], Any]) -> None:
    """A command whose failure changes nothing, e.g. dropping a subscription
    that does not exist."""
    with suppress(imaplib.IMAP4.error):
        command()


def quietly_logout(client: Any) -> None:
    try:
        client.logout()
    except (imaplib.IMAP4.error, OSError):
        # The connection is spoiled, and the library keeps its socket.
        with suppress(Exception):
            client.shutdown()


def uidvalidity(answer: Any) -> int:
    """What SELECT or STATUS reported. A server must report it (RFC 3501), and
    without it no id of this adapter can be made."""
    value = answer.get(b"UIDVALIDITY")
    if value is None:
        raise ProviderError("the mail server reported no UIDVALIDITY")
    return int(value)
