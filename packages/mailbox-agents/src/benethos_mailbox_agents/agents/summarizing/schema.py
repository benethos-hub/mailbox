"""What the model must answer in each form, and the text it is given."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from ...records import MailMessage

__all__ = [
    "CARD",
    "FIELDS",
    "FORMS",
    "LABELS",
    "MAX_ADDRESS",
    "MAX_ANSWER_TOTAL",
    "MAX_NAME",
    "MAX_SUBJECT",
    "MAX_TEXT",
    "PASSAGES",
    "Answer",
    "Card",
    "Quoted",
    "Quotes",
    "Text",
    "parts",
    "render",
]

# The two labels: the mail wants something of the owner, or it tells.
LABELS = ("asks", "informs")

# The fields of the form card, each optional, with what it means. The
# prompt names them, the schema holds one entry per name.
CARD: dict[str, str] = {
    "gist": "what the e-mail says, in one sentence",
    "request": "what the sender wants the owner to do, only for `asks`",
    "deadline": "the date or time by which it is wanted",
    "amount": "a sum of money it names, with its currency",
}

# The passages of the form quotes, each its own quote.
PASSAGES = ("passage_1", "passage_2", "passage_3")

# The field of the form text: a paragraph, with the passage it mainly
# rests on as its quote, and up to two more as passage_2 and passage_3.
TEXT = "text"

# Every field a decision of the agent may hold, in every form.
FIELDS = (*CARD, *PASSAGES, TEXT)

# The longest value or quote of an answer. The paragraph of the form text
# may be longer: the runtime holds it to Limits.answer_text of the agent.
MAX_VALUE = 300

MAX_TEXT = 8000

# The sender's name and the subject are cut here. A stranger chooses
# both, so no mail can blow up a call. The same cut goes to the model and
# to the evidence check.
MAX_SUBJECT = 300
MAX_NAME = 300
# The sender's address is cut here, as much as the mail standards allow.
MAX_ADDRESS = 320

# The most text a whole answer may hold, all its quotes and values
# together, as for inquiries. Checked after parsing as well.
MAX_ANSWER_TOTAL = 2000


class Quoted(BaseModel):
    """One field: its value, and the passage of the mail that says it."""

    model_config = ConfigDict(extra="forbid")

    value: str
    quote: str


class Answer(BaseModel):
    """The label and its quote, which every form answers."""

    model_config = ConfigDict(extra="forbid")

    label: Literal["asks", "informs"]
    quote: str

    @model_validator(mode="after")
    def _within_its_limits(self) -> Answer:
        total = sum(len(text) for text in _texts(self.model_dump()))
        if total > MAX_ANSWER_TOTAL:
            raise ValueError(f"more than {MAX_ANSWER_TOTAL} characters in all")
        if any(len(text) > MAX_VALUE for text in self._short()):
            raise ValueError(f"a value or quote of more than {MAX_VALUE} characters")
        return self

    def _short(self) -> list[str]:
        """The values and quotes held to :data:`MAX_VALUE`: all of them."""
        return _texts(self.model_dump())

    def found(self) -> list[tuple[str, str, str]]:
        """Each field the answer fills: its name, its value and its quote."""
        return []


class Card(Answer):
    """The form card: the label and four fields, each null as a whole when
    the mail does not say it."""

    gist: Quoted | None
    request: Quoted | None
    deadline: Quoted | None
    amount: Quoted | None

    def found(self) -> list[tuple[str, str, str]]:
        filled = []
        for name in CARD:
            given: Quoted | None = getattr(self, name)
            if name == "request" and self.label != "asks":
                continue
            if given is not None and given.value.strip() and given.quote:
                filled.append((name, given.value.strip(), given.quote))
        return filled


class Quotes(Answer):
    """The form quotes: the label and up to three passages of the mail,
    nothing the model wrote."""

    passage_1: str | None
    passage_2: str | None
    passage_3: str | None

    def found(self) -> list[tuple[str, str, str]]:
        filled = []
        for name in PASSAGES:
            given: str | None = getattr(self, name)
            if given is not None and given.strip():
                filled.append((name, given.strip(), given))
        return filled


class Text(Answer):
    """The form text: the label, a paragraph with the passage it mainly
    rests on, and up to two more passages, each its own quote. A paragraph
    whose main passage is not found is dropped."""

    text: Quoted | None
    passage_2: str | None
    passage_3: str | None

    def _short(self) -> list[str]:
        """Every value and quote but the paragraph itself."""
        dump = self.model_dump()
        if dump["text"] is not None:
            dump["text"] = {"quote": dump["text"]["quote"]}
        return _texts(dump)

    def found(self) -> list[tuple[str, str, str]]:
        filled = []
        if self.text is not None and self.text.value.strip() and self.text.quote:
            filled.append((TEXT, self.text.value.strip(), self.text.quote))
        for name in PASSAGES[1:]:
            given: str | None = getattr(self, name)
            if given is not None and given.strip():
                filled.append((name, given.strip(), given))
        return filled


# The schema of each form by its name, as MAILBOX_AGENTS_SUMMARIZING_FORM
# names it.
FORMS: dict[str, type[Answer]] = {"card": Card, "quotes": Quotes, "text": Text}


def _texts(value: object) -> list[str]:
    """Every string in ``value``, nested ones among them."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _texts(item)]
    return []


def render(message: MailMessage, earlier: Sequence[MailMessage] = ()) -> str:
    """The content of one call: sender, subject and text. With the earlier
    mails of its thread, each of them first, oldest first, and the mail to
    summarize last."""
    if not earlier:
        return _one(message)
    count = len(earlier)
    blocks = [
        f"Earlier e-mail {n} of {count}\n{_one(found)}"
        for n, found in enumerate(earlier, start=1)
    ]
    blocks.append(f"The e-mail to summarize\n{_one(message)}")
    return "\n\n".join(blocks)


def _one(message: MailMessage) -> str:
    lines = []
    if message.sender is not None:
        lines.append(f"From: {_named(message)}")
    lines.append(f"Subject: {_subject(message)}")
    return "\n".join(lines) + "\n\n" + message.text[:MAX_TEXT]


def parts(message: MailMessage, earlier: Sequence[MailMessage] = ()) -> list[str]:
    """The parts of the mails :func:`render` gives the model, without their
    frame: what a quote is looked up in."""
    return [
        part
        for found in (*earlier, message)
        for part in (_named(found), _subject(found), found.text[:MAX_TEXT])
    ]


def _named(message: MailMessage) -> str:
    sender = message.sender
    if sender is None:
        return ""
    name = (sender.name or "")[:MAX_NAME]
    email = sender.email[:MAX_ADDRESS]
    return f"{name} <{email}>" if name else email


def _subject(message: MailMessage) -> str:
    return (message.subject or "")[:MAX_SUBJECT]
