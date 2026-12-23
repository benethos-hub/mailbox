"""The secrets a program holds in plain text, kept out of what it writes.

The second line of defence (CONCEPT 7.4): no code logs a secret or puts
one into an error text on purpose. Whatever still carries one, a
library's message or a traceback, is written with ``***`` in its place,
also where it stands as a URL, JSON or Python writes it. Not in base64,
as in the header of a basic sign-in, which holds the user name as well.
A secret is noted where it is decrypted or received. The newest
``KEPT`` are held: access tokens come anew every hour, and one in use
is noted again on its next decryption.

The one module of the package with state of its own: a secret noted
where it is decrypted must be masked wherever a text is written, in every
layer and in the log, so the noted secrets are held process-wide.
"""

from __future__ import annotations

import json
import re
import threading
from collections import OrderedDict
from collections.abc import Iterable
from urllib.parse import unquote

MASK = "***"
# Shorter values are not masked: a password "a" would hide every "a".
SHORTEST = 6
# Enough for the passwords and tokens of some hundred accounts at once. A
# line of the log is searched for each.
KEPT = 2048

# Each secret with the forms a text may hold it in.
_known: OrderedDict[str, frozenset[str]] = OrderedDict()
# Every form, the longest first, and those of them a URL decodes to. None
# after a change, until they are asked.
_forms: tuple[list[str], list[str]] | None = None
_lock = threading.Lock()

_ENCODED = re.compile(r"(?:%[0-9A-Fa-f]{2})+")


def note(secret: str) -> None:
    """Mask ``secret`` from now on, in every text ``redact`` sees."""
    global _forms
    if len(secret) < SHORTEST:
        return
    with _lock:
        if secret not in _known:
            _known[secret] = _forms_of(secret)
            _forms = None
        _known.move_to_end(secret)
        while len(_known) > KEPT:
            _known.popitem(last=False)


def _forms_of(secret: str) -> frozenset[str]:
    """``secret`` as it is, in the query of a URL, in JSON, whose writers
    may escape the slash too, and in Python's ``repr``. With characters
    encoded it is looked for in ``redact``."""
    return _in_a_query(secret) | frozenset(
        {
            json.dumps(secret)[1:-1],
            json.dumps(secret)[1:-1].replace("/", "\\/"),
            json.dumps(secret, ensure_ascii=False)[1:-1],
            repr(secret)[1:-1],
        }
    )


def _in_a_query(secret: str) -> frozenset[str]:
    """``secret`` decoded from a URL: the query of one may write a blank
    as ``+``."""
    return frozenset({secret, secret.replace(" ", "+")})


def _in_a_url(form: str) -> re.Pattern[str]:
    """``form`` with any of its characters as a URL encodes them: each byte
    as ``%`` and two digits, in either case."""
    return re.compile("".join(map(_encoded_or_not, form)))


def _longest_first(forms: Iterable[frozenset[str]]) -> list[str]:
    return sorted(set().union(*forms), key=len, reverse=True)


def _encoded_or_not(char: str) -> str:
    """Any character may stand encoded: which ones a writer encodes, and
    with digits of which case, differs from one to the next. Some encode
    ``~``, which no URL needs."""
    encoded = "".join(
        "%" + "".join(f"[{digit}{digit.lower()}]" for digit in f"{byte:02X}")
        for byte in char.encode("utf-8", errors="replace")
    )
    return f"(?:{re.escape(char)}|{encoded})"


def forget() -> None:
    """No secret is noted any more. For tests, which each start with
    none."""
    global _forms
    with _lock:
        _known.clear()
        _forms = None


def redact(text: str) -> str:
    """``text`` with every noted secret masked, the longest first, so one
    secret inside another leaves nothing of the longer behind."""
    global _forms
    with _lock:
        if _forms is None:
            _forms = (
                _longest_first(_known.values()),
                _longest_first(map(_in_a_query, _known)),
            )
        known, decoded_forms = _forms
    if "%" in text:
        decoded = _ENCODED.sub(lambda found: unquote(found.group()), text)
        for form in decoded_forms:
            if form in decoded:
                text = _in_a_url(form).sub(MASK, text)
    for form in known:
        if form in text:
            text = text.replace(form, MASK)
    return text
