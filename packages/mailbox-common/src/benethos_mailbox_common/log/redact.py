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
import threading
from collections import OrderedDict
from urllib.parse import quote, quote_plus

MASK = "***"
# Shorter values are not masked: a password "a" would hide every "a".
SHORTEST = 6
# Enough for the passwords and tokens of some hundred accounts at once. A
# line of the log is searched for each.
KEPT = 2048

# Each secret with the forms a text may hold it in.
_known: OrderedDict[str, frozenset[str]] = OrderedDict()
# Every form, the longest first. None after a change, until it is asked.
_forms: list[str] | None = None
_lock = threading.Lock()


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
    """``secret`` as it is, in a URL, in JSON and in Python's ``repr``."""
    return frozenset(
        {
            secret,
            quote(secret, safe="", errors="replace"),
            quote(secret, errors="replace"),
            quote_plus(secret, errors="replace"),
            json.dumps(secret)[1:-1],
            json.dumps(secret, ensure_ascii=False)[1:-1],
            repr(secret)[1:-1],
        }
    )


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
            _forms = sorted(set().union(*_known.values()), key=len, reverse=True)
        known = _forms
    for secret in known:
        if secret in text:
            text = text.replace(secret, MASK)
    return text
