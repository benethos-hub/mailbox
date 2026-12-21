"""A refusal as the pages say it (docs/mailbox-service/ui/pages.md 4.7).

The domain's texts stay as they are, for the API and the log. The pages
put the refusals a person meets most into their own words, with "you"
and the labels of the page, and make a sentence of every other one: a
capital where it starts with a word, and a full stop.
"""

from __future__ import annotations

import re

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
        re.compile(r"the webhook url must be http or https, with a host"),
        "The URL starts with https:// or http:// and names a host.",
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
    "sending draft key app connection device passkey".split()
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
    """A refusal of the domain as a page says it."""
    for pattern, words in _IN_PAGE_WORDS:
        if pattern.fullmatch(message.strip()):
            return words
    return sentence(message)
