"""The label of summarizing by rules alone, with no field.

A message asks something of the owner when its text holds a question,
a phrase of a request in German or English, or a date after "bis", "by"
or "until". See docs/mailbox-agents/concept/agent-summarizing.md.
"""

from __future__ import annotations

import re
import unicodedata

from ...records import Decision, MailMessage

__all__ = ["QUESTION", "REQUEST", "WANTED_BY", "baseline"]

# A question mark at the end of a word, not one inside a link.
QUESTION = re.compile(r"\?(?:\s|$)")

# Phrases of a request, compared in lower case.
REQUEST = (
    "bitte",
    "können sie",
    "könnten sie",
    "kannst du",
    "könntest du",
    "würden sie",
    "wir bitten",
    "ich bitte",
    "rückmeldung",
    "please",
    "could you",
    "can you",
    "would you",
    "let me know",
    "kindly",
)

# A date after bis, by or until: a day and a month in figures, an ISO
# date, a day with a month's name, or a weekday.
WANTED_BY = re.compile(
    r"\b(?:bis|by|until)\b(?:\s+(?:zum|spätestens|end of|ende))?\s+"
    r"(?:\d{1,2}\.\s?\d{1,2}\.|\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th|\.)?\s+[a-zä]+"
    r"|(?:montag|dienstag|mittwoch|donnerstag|freitag|monday|tuesday|wednesday"
    r"|thursday|friday|morgen|tomorrow)\b)",
)


def baseline(message: MailMessage) -> Decision:
    text = unicodedata.normalize(
        "NFC", f"{message.subject or ''}\n{message.text[:4000]}"
    ).casefold()
    asks = (
        QUESTION.search(text) is not None
        or any(phrase in text for phrase in REQUEST)
        or WANTED_BY.search(text) is not None
    )
    return Decision(label="asks" if asks else "informs", source="baseline")
