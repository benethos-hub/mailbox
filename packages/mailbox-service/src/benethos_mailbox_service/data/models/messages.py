"""Messages as read, their attachments, and changes to them."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from .accounts import Mark

MARKS = frozenset(m.value for m in Mark)


def in_utc(value: datetime) -> datetime | None:
    """The same instant, written in UTC. A time without a zone is
    refused: it names no instant. A time UTC cannot write, past the last
    or before the first day once its offset is taken off, counts as no
    time and reads as None."""
    if value.tzinfo is None:
        raise ValueError("a time needs its zone")
    try:
        return value.astimezone(UTC)
    except OverflowError:
        return None


# A time of a mail the API returns, in UTC on every provider. For fields
# that may be None: a time UTC cannot write becomes None.
UtcTime = Annotated[datetime, AfterValidator(in_utc)]


class MessageReference(BaseModel):
    """Reply to or forward a message of the same account. The service sets
    the recipients of a reply where none are given, the subject prefix,
    In-Reply-To, References and the quote."""

    message_id: str
    action: Literal["reply", "reply_all", "forward"]
    forward_as: Literal["inline", "attachment"] = Field(
        default="inline",
        description=(
            "`inline`: quoted with its headers, its attachments attached. "
            "`attachment`: the unchanged original as `message/rfc822`, or "
            "as the file `forwarded.eml` where it cannot be written in 7 "
            "bits, such as a body beyond ASCII that names no charset. "
            "Ignored for replies."
        ),
    )
    quote: bool = Field(
        default=True,
        description=(
            "`false`: the text holds the quote already, e.g. a stored draft "
            "edited as a whole. The link to the original stays (In-Reply-To, "
            "References, the mark on the original after sending), but nothing "
            "of the original is added: no quote, no forwarded original, none "
            "of its attachments."
        ),
    )


class Address(BaseModel):
    email: str
    name: str | None = None


# Why a sender check is unknown: the account, or the message.
SenderCheckReason = Literal[
    "account",
    "no_entry",
    "several_entries",
    "unreadable",
    "from_differs",
    "other_domain",
    "error",
    "no_proof",
]


# The check a sender check's result comes from.
SenderCheckMethod = Literal["dmarc", "dkim", "spf"]


class SenderCheck(BaseModel):
    """What the account's receiving server stated about the domain in
    `from`, read from its one Authentication-Results entry. A fact about
    the sender's domain, never about the content."""

    result: Literal["pass", "fail", "unknown"] = Field(
        description="`pass`: the server confirmed the domain in `from`. "
        "`fail`: its DMARC check of that domain failed. `unknown`: nothing "
        "can be told, `reason` says why. Unknown is no failure."
    )
    domain: str | None = Field(
        default=None,
        description="The domain the server stated something about, a host "
        "name in lower case. Null without one.",
    )
    matches_from: bool | None = Field(
        default=None,
        description="Whether `domain` is the domain in `from`. Null without `domain`.",
    )
    method: SenderCheckMethod | None = Field(
        default=None, description="The check the result comes from."
    )
    reason: SenderCheckReason | None = Field(
        default=None,
        description="Why the result is `unknown`. `account`: the account "
        "cannot tell, see its `capabilities`. `no_entry`: no entry of the "
        "receiving server. `several_entries`: several that disagree. `unreadable`: "
        "the entry or the sender cannot be read. `from_differs`: DMARC "
        "passed for another domain, or without naming one. `other_domain`: "
        "DKIM or SPF passed for another domain only. `error`: a check ended "
        "in an error. "
        "`no_proof`: nothing confirms the domain in `from`.",
    )


# Where the account cannot tell.
UNKNOWN_ACCOUNT = SenderCheck(result="unknown", reason="account")


class MessageSummary(BaseModel):
    id: str
    account_id: str | None = None
    thread_id: str | None = None
    folder_ids: list[str] = Field(default_factory=list)
    subject: str | None = None
    sender: Address | None = Field(default=None, alias="from")
    to: list[Address] = Field(default_factory=list)
    date: UtcTime | None = Field(
        default=None,
        description="The Date header: when the sender wrote the message, as "
        "every mail program shows it, in UTC. Null without one.",
    )
    received: UtcTime | None = Field(
        default=None,
        description="When the account received the message, in UTC. Lists "
        "sort by it, and `after` and `before` compare it. On POP3 it is read "
        "from the topmost `Received` header, and null without one.",
    )
    snippet: str | None = None
    unread: bool = False
    starred: bool = False
    keywords: list[str] = Field(
        default_factory=list,
        description=(
            "Further flags, the marks named as in JMAP: `$answered`, "
            "`$forwarded`, `$draft`, and the provider's own keywords as it "
            "spells them, compared without case. Notes a server keeps for "
            "itself, such as `$hasnoattachment`, are left out."
        ),
    )
    has_attachments: bool = Field(
        default=False,
        description="Whether the message has a part a person sees as an "
        "attachment, not one the body shows in its place such as an image in "
        "the HTML. Counted the same way in a list and in a whole message, "
        "except in a list of a POP3 account, which reads the headers alone "
        "and guesses from them: whether the message is multipart/mixed.",
    )
    sender_check: SenderCheck = Field(
        default_factory=lambda: UNKNOWN_ACCOUNT.model_copy(),
        description="What the account's receiving server stated about the "
        "domain in `from`, read from its Authentication-Results entry. A "
        "fact about the sender's domain, never about the content. See "
        "`capabilities` of the account for whether it can be other than "
        "`unknown`.",
    )

    model_config = {"populate_by_name": True, "serialize_by_alias": True}


def received_or_written(message: MessageSummary) -> datetime | None:
    """When a message came, for order: its received time, else its Date
    header, as on a POP3 mail without a ``Received`` header."""
    return message.received or message.date


class Attachment(BaseModel):
    """A file of a message. A mail attached to it is one, and so is each
    file of that mail, down to 20 mails in one another: the one below is
    listed and not opened."""

    id: str
    filename: str | None = None
    content_type: str
    size: int
    inline: bool = False


class AttachmentContent(BaseModel):
    """An attachment with its bytes, for download."""

    filename: str | None = None
    content_type: str
    data: bytes
    # The charset its part names, None where it names none.
    charset: str | None = None


class Message(MessageSummary):
    cc: list[Address] = Field(default_factory=list)
    bcc: list[Address] = Field(default_factory=list)
    reply_to: list[Address] = Field(default_factory=list)
    message_id_header: str | None = None
    in_reply_to: str | None = None
    text_body: str | None = None
    html_body: str | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    reference: MessageReference | None = Field(
        default=None,
        description=(
            "Of a draft: the message it answers or forwards, used when it is "
            "sent. To change the draft as a whole and keep this link, pass it "
            "back to `update_draft` with `quote: false`."
        ),
    )


# Search text on one line: a line break would end the IMAP command and start
# another one of the caller's choosing.
SEARCH_TEXT_PATTERN = r"^[^\x00-\x1f\x7f]{1,200}$"


class MessageFilter(BaseModel):
    """What a list keeps. Fields left out do not filter. Several narrow it
    down together."""

    text: str | None = Field(default=None, pattern=SEARCH_TEXT_PATTERN)
    sender: str | None = Field(default=None, pattern=SEARCH_TEXT_PATTERN)
    to: str | None = Field(default=None, pattern=SEARCH_TEXT_PATTERN)
    subject: str | None = Field(default=None, pattern=SEARCH_TEXT_PATTERN)
    # Received on or after this day, and before this day.
    after: date | None = None
    before: date | None = None
    unread: bool | None = None
    starred: bool | None = None
    has_attachments: bool | None = None

    def flags_match(self, message: MessageSummary) -> bool:
        """Whether ``message`` is unread, starred and has attachments as
        asked. The rest of the filter is not looked at."""
        return (
            (self.unread is None or message.unread == self.unread)
            and (self.starred is None or message.starred == self.starred)
            and (
                self.has_attachments is None
                or message.has_attachments == self.has_attachments
            )
        )


# A keyword on one line, not a system flag (those start with a
# backslash). An Outlook category may hold spaces: IMAP and JMAP take an
# atom alone, and answer anything else with 400.
KEYWORD_PATTERN = r"^[^\x00-\x1f\x7f\\][^\x00-\x1f\x7f]{0,99}$"
# Notes a server keeps for itself, not keywords of the message (UNIFORM
# 6.2): one repeats has_attachments, the others are its bookkeeping.
SERVER_NOTES = frozenset(
    {"$hasattachment", "$hasnoattachment", "$mdnsent", "$submitpending", "$submitted"}
)


def as_keyword(found: str) -> str | None:
    """A provider's keyword as the API answers it: a mark in the spelling
    of RFC 8621, any other as the provider spells it, a server note not
    at all. Keywords compare without case."""
    lowered = found.lower()
    if lowered in SERVER_NOTES:
        return None
    return lowered if lowered in MARKS else found


# Keywords that would bypass unread, starred or deletion.
RESERVED_KEYWORDS = frozenset({"$seen", "$flagged", "$deleted", "$recent"})


Keywords = Annotated[
    list[Annotated[str, Field(pattern=KEYWORD_PATTERN)]] | None,
    Field(max_length=50),
]
FolderIds = Annotated[list[str] | None, Field(max_length=20)]


class MessageUpdate(BaseModel):
    """What ``PATCH`` changes on a message. Fields left out stay as they are."""

    unread: bool | None = None
    starred: bool | None = None
    keywords: Keywords = Field(
        default=None,
        description=(
            "Replaces the keywords. A mark the message has, such as "
            "`$answered`, stays until `remove_keywords` names it. Needs "
            "`keywords`. A mark in the list needs to be among the account's "
            "`marks.written`. For clients of your own: the MCP server and the "
            "UI add and remove."
        ),
    )
    add_keywords: Keywords = Field(
        default=None, description="Added to the keywords it has. Not beside `keywords`."
    )
    remove_keywords: Keywords = Field(
        default=None,
        description="Taken off the keywords it has. Not beside `keywords`.",
    )
    folder_ids: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description=(
            "The folders the message is to be in, by id or by a role such as "
            "`archive`. A change moves it, and the id stays. `archive` on an "
            "account without an archive folder is its own folder of the role "
            "`all`, where it has one: the message leaves its other folders. "
            "Needs `move`, and more than one folder `labels`."
        ),
    )
    add_folder_ids: FolderIds = Field(
        default=None,
        description=(
            "Folders the message is to be in as well, by id or by a role, such "
            "as a Gmail label. Only where a message can be in several folders "
            "(`labels`). Not beside `folder_ids`."
        ),
    )
    remove_folder_ids: FolderIds = Field(
        default=None,
        description=(
            "Folders the message is to leave, by id or by a role. Only where a "
            "message can be in several folders (`labels`), and one folder at "
            "least stays. Not beside `folder_ids`."
        ),
    )

    @field_validator("keywords", "add_keywords", "remove_keywords")
    @classmethod
    def _no_reserved_keywords(cls, keywords: list[str] | None) -> list[str] | None:
        reserved = sorted({k.lower() for k in keywords or []} & RESERVED_KEYWORDS)
        if reserved:
            raise ValueError(
                f"{', '.join(reserved)}: use unread, starred or a delete instead"
            )
        return keywords

    @model_validator(mode="after")
    def _replace_or_add(self) -> MessageUpdate:
        if self.keywords is not None and (self.add_keywords or self.remove_keywords):
            raise ValueError("keywords replaces them: not beside add or remove")
        if self.folder_ids is not None and (
            self.add_folder_ids or self.remove_folder_ids
        ):
            raise ValueError("folder_ids replaces them: not beside add or remove")
        both = {k.lower() for k in self.add_keywords or []} & {
            k.lower() for k in self.remove_keywords or []
        }
        both |= set(self.add_folder_ids or []) & set(self.remove_folder_ids or [])
        if both:
            raise ValueError(f"added and removed at once: {', '.join(sorted(both))}")
        return self

    @property
    def changes_keywords(self) -> bool:
        return (
            self.keywords is not None
            or bool(self.add_keywords)
            or bool(self.remove_keywords)
        )

    @property
    def changes_folders(self) -> bool:
        return (
            self.folder_ids is not None
            or bool(self.add_folder_ids)
            or bool(self.remove_folder_ids)
        )

    @property
    def adds_or_removes_folders(self) -> bool:
        return bool(self.add_folder_ids) or bool(self.remove_folder_ids)

    def named_folders(self) -> list[str]:
        """Every folder the change names: those to be in, to join and to
        leave."""
        return [
            *(self.folder_ids or []),
            *(self.add_folder_ids or []),
            *(self.remove_folder_ids or []),
        ]

    def keywords_after(self, current: Iterable[str]) -> dict[str, str] | None:
        """The keywords of a message that has ``current`` once changed, by
        their lower case: one it has as it is spelled there, a new one as
        the caller spelled it. A list that replaces them keeps the marks
        it has: only ``remove_keywords`` takes one off. None where the
        keywords stay as they are."""
        if not self.changes_keywords:
            return None
        have = {k.lower(): k for k in current}
        if self.keywords is not None:
            marks = {lower: k for lower, k in have.items() if lower in MARKS}
            return marks | {k.lower(): have.get(k.lower(), k) for k in self.keywords}
        for keyword in self.remove_keywords or []:
            have.pop(keyword.lower(), None)
        for keyword in self.add_keywords or []:
            have.setdefault(keyword.lower(), keyword)
        return have

    def new_keywords(self) -> list[str]:
        """Every keyword the change sets or adds, as the caller spelled it."""
        return [*(self.keywords or []), *(self.add_keywords or [])]

    def folders_after(self, current: Iterable[str]) -> list[str] | None:
        """The folders of a message that is in ``current`` once changed, in
        the order named. None where it stays where it is."""
        if self.folder_ids is not None:
            return list(dict.fromkeys(self.folder_ids))
        if not self.adds_or_removes_folders:
            return None
        removed = set(self.remove_folder_ids or [])
        kept = [f for f in current if f not in removed]
        return list(dict.fromkeys([*kept, *(self.add_folder_ids or [])]))
