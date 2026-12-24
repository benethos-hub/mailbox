"""A refusal as the pages say it (docs/mailbox-service/ui/pages.md 4.7).

The domain's texts stay as they are, for the API and the log. The pages
put the refusals a person meets most into their own words, with "you"
and the labels of the page, and make a sentence of every other one: a
capital where it starts with a word, and a full stop.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from http import HTTPStatus

# The refusals a person meets most, by the domain's text, as a page says them.
_IN_PAGE_WORDS = (
    (
        re.compile(r"the (current )?password is not right"),
        "Your password is not right.",
    ),
    (
        re.compile(r"cannot grant or manage rights the caller lacks"),
        "You can hand out only rights you hold yourself.",
    ),
    (
        re.compile(r"a grant needs at least one account or '\*'"),
        "Each grant needs its accounts: choose at least one, or every account.",
    ),
    (
        re.compile(r"a message needs at least one recipient"),
        "Name at least one recipient in To, Cc or Bcc.",
    ),
    (
        re.compile(r"send_at (lies in the past|lies more than \d+ days ahead)"),
        r"The time \1.",
    ),
    (
        re.compile(r"the webhook url must be http or https, with a host"),
        "The URL starts with https:// or http:// and names a host.",
    ),
    # A setting of an account, said at its field.
    (
        re.compile(r"settings\.\w+ must be a port from 1 to 65535"),
        "The port is a number from 1 to 65535.",
    ),
    (re.compile(r"an? .+ needs settings\.host"), "Name the server."),
    (re.compile(r"an? .+ needs settings\.username"), "Name the login name."),
    (re.compile(r"settings\.\w+ must be (.+)"), r"This must be \1."),
    (
        re.compile(r"the settings file names (.+) already"),
        r"The configuration names \1 already.",
    ),
)

# The first words a refusal of the domain starts with. Only these take a
# capital, so a refusal that starts with what was typed, such as
# "abc is no number", keeps it as typed.
_STARTS = frozenset(
    "a an the no not nothing cannot only this that there it each every one "
    "unknown invalid "
    "some more too at choose tick name enter give grant message account "
    "user role webhook folder token setting password code search send "
    "sending draft key app connection device passkey you".split()
)
_FIRST = re.compile(r"[a-z]+(?=[\s:,]|$)")


def sentence(text: str) -> str:
    """``text`` as a sentence: a capital where it starts with one of the
    usual words, and a full stop where it has no end of its own."""
    text = text.strip()
    if not text:
        return text
    first = _FIRST.match(text)
    if first and first[0] in _STARTS:
        text = text[0].upper() + text[1:]
    return text if text[-1] in ".!?" else f"{text}."


def in_page_words(message: str) -> str:
    """A refusal of the domain as a page says it: a right missing and a
    record not found as the error pages say them, without an id."""
    for pattern, words in _IN_PAGE_WORDS:
        found = pattern.fullmatch(message.strip())
        if found:
            return found.expand(words)
    said = _right_or_gone(message.strip(), opening=False)
    return said if said is not None else sentence(message)


# A refusal of the domain that an error page meets: a right missing, a
# record not found. Its text stays small under the sentence, so the
# operation it names can still be read.
_MISSING_RIGHT = re.compile(r"missing right: ([a-z_]+)(.*)")
# The account a missing right names, said without its id.
_ON_ACCOUNT = re.compile(r" on account \S+")
_TITLES = {403: "Not allowed", 404: "Not found"}
_NOT_FOUND = " not found"

# The kinds of record the service names in "<kind> <name> not found"
# (``errors.missing``), so that a name with a space stays out of the
# kind. A test holds it to the kinds the code names.
KINDS = (
    "account",
    "activity",
    "attachment",
    "connection",
    "device",
    "draft",
    "folder",
    "key",
    "message",
    "outbox job",
    "passkey",
    "role",
    "send",
    "thread",
    "token",
    "user",
    "webhook",
)
_LONGEST_FIRST = sorted(KINDS, key=len, reverse=True)


def _kind_gone(message: str) -> str | None:
    """The kind of record ``message`` says is not found, None for any
    other text."""
    if not message.endswith(_NOT_FOUND):
        return None
    said = message[: -len(_NOT_FOUND)].lower()
    for kind in _LONGEST_FIRST:
        if said == kind or said.startswith(f"{kind} "):
            return kind
    return None


# A page of a list opened long after the one before it, or after the
# service started anew.
_NO_CURSOR = "invalid cursor"
_LIST_OVER = "This list cannot be continued from here any more. Open it again."


@dataclass(frozen=True, slots=True)
class ErrorWords:
    """What an error page says: its ``title``, its ``sentence`` and the
    domain's text as ``detail``, None where the sentence is that text."""

    title: str
    sentence: str
    detail: str | None


def _right_or_gone(message: str, opening: bool) -> str | None:
    """A missing right or a record not found as a sentence of the page,
    the id left out, None for any other text. ``opening`` as below."""
    right = _MISSING_RIGHT.fullmatch(message)
    if right:
        what = "open this page" if opening else "do this"
        where = _ON_ACCOUNT.sub(" on this account", right[2])
        needs = right[1].replace("_", " ") + where
        return f"You may not {what}. It needs the right to {needs}."
    gone = _kind_gone(message)
    if gone:
        return f"This {gone} does not exist, or no longer."
    return None


def error_words(status: int, message: str, opening: bool) -> ErrorWords:
    """An error page's words for ``message`` with ``status``. ``opening``
    is a request that opens a page, not one that changes something."""
    title = _TITLES.get(status) or HTTPStatus(status).phrase
    said = _right_or_gone(message, opening)
    if said is not None and (status == 404 or _MISSING_RIGHT.fullmatch(message)):
        return ErrorWords(title, said, message)
    if status == 400 and message == _NO_CURSOR:
        return ErrorWords(title, _LIST_OVER, message)
    if status == 404 and message == HTTPStatus.NOT_FOUND.phrase:
        return ErrorWords(title, "There is no page at this address.", None)
    return ErrorWords(title, sentence(message), None)
