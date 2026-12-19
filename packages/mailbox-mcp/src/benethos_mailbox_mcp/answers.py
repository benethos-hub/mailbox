"""What a tool answers as JSON, by name, field by field.

The MCP library makes a tool's output schema from these, so a client
knows the fields before it calls. A key without a value is left out
rather than sent as null, since the model reads every key: those are
``NotRequired``. ``render`` fills them.
"""

from __future__ import annotations

from typing import Annotated, Literal, NotRequired, get_args

from pydantic import Field

# TypedDict of typing_extensions, not of typing: pydantic reads the one
# of typing only from Python 3.12 on.
from typing_extensions import TypedDict

# A field whose name does not carry its meaning gets a description, which
# reaches the output schema. The others go without.
NextCursor = Annotated[
    str | None,
    Field(description="Pass it as cursor for the next page. null at the end"),
]
MessageIdHeader = Annotated[str, Field(description="The Message-ID header of the mail")]
JobId = Annotated[str, Field(description="For cancel_send and list_outbox")]
DueAt = Annotated[str, Field(description="When the next attempt is due")]
DraftId = Annotated[str, Field(description="The draft kept until the mail went out")]
# The states of a send of the outbox, as the API names them.
OutboxJobState = Literal[
    "queued", "sending", "copying", "sent", "failed", "unknown", "cancelled"
]
_STATES = get_args(OutboxJobState)
JobState = Annotated[
    str,
    Field(description=", ".join(_STATES[:-1]) + " or " + _STATES[-1]),
]


class SenderCheck(TypedDict):
    """The receiving server's check of the domain in from: its result,
    the domain where it named one, and why it is unknown."""

    result: Annotated[str, Field(description="pass, fail or unknown")]
    domain: NotRequired[
        Annotated[str, Field(description="The domain the receiving server checked")]
    ]
    reason: NotRequired[Annotated[str, Field(description="Why the result is unknown")]]


# A message in a list, without what the model does not need. "from" is
# a keyword of Python, so this one is written as a call.
Summary = TypedDict(
    "Summary",
    {
        "id": str,
        "account_id": Annotated[
            str | None, Field(description="The account the mail is in")
        ],
        "date": Annotated[
            str | None,
            Field(description="The Date header, else when it was received"),
        ],
        "from": Annotated[str, Field(description="The sender as the mail names it")],
        "subject": str | None,
        "unread": bool,
        "starred": bool,
        "has_attachments": bool,
        "folders": Annotated[
            list[str], Field(description="Ids of the folders it is in")
        ],
        "sender_check": SenderCheck,
        "received": NotRequired[
            Annotated[
                str,
                Field(
                    description="When it arrived, named where that is another "
                    "day than date. The filters by day and the order go by it"
                ),
            ]
        ],
        "marks": NotRequired[
            Annotated[
                list[str], Field(description="Marks a mail program shows, in words")
            ]
        ],
        "keywords": NotRequired[
            Annotated[list[str], Field(description="Its other keywords")]
        ],
        "thread_id": NotRequired[
            Annotated[str, Field(description="Its conversation, for get_thread")]
        ],
        "snippet": NotRequired[
            Annotated[str, Field(description="The start of its text")]
        ],
    },
)


class Page(TypedDict):
    """A page of summaries, with the accounts that did not answer."""

    messages: list[Summary]
    next_cursor: NextCursor
    note: str
    accounts_not_answering: NotRequired[
        Annotated[
            list[str],
            Field(
                description="Accounts that did not answer: their mail is missing here"
            ),
        ]
    ]


class Change(TypedDict):
    """A change of the feed: its type and the message's ids."""

    type: Annotated[str, Field(description="What happened, such as message.created")]
    id: Annotated[str, Field(description="The mail, for get_message")]
    account_id: str
    at: Annotated[str, Field(description="When the service noticed the change")]


class Changes(TypedDict):
    """A page of the change feed, and the state to pass as since."""

    changes: list[Change]
    state: Annotated[str, Field(description="Pass it as since the next time")]
    more: Annotated[
        bool, Field(description="true: more changes wait, call again with state")
    ]
    note: str


class Failure(TypedDict):
    """A message a batch could not change, and why."""

    id: str
    error: Annotated[str, Field(description="Why it was not changed")]


class Outcome(TypedDict):
    """A batch: the ids done, and per failed id why not."""

    done: Annotated[list[str], Field(description="Ids of the mails changed")]
    failed: Annotated[list[Failure], Field(description="The mails not changed")]


class Folder(TypedDict):
    """A folder of an account."""

    id: str
    name: str
    role: Annotated[
        str | None,
        Field(
            description="inbox, sent, drafts, trash, junk, archive or all. "
            "null for a folder without a role"
        ),
    ]
    parent: Annotated[
        str | None, Field(description="Id of the folder it is in. null at the top")
    ]
    unread: Annotated[
        int | None, Field(description="null where the mail server names none")
    ]
    total: Annotated[
        int | None, Field(description="null where the mail server names none")
    ]


class FolderName(TypedDict):
    """A folder just made, renamed or moved: its id from now on."""

    id: Annotated[str, Field(description="Its id from now on")]
    name: str


class Account(TypedDict):
    """An account, what the caller may do there, and what it lacks."""

    id: str
    email: str
    name: str | None
    can: Annotated[
        list[str],
        Field(
            description="What this token may do here: read, write, drafts, send, share"
        ),
    ]
    unsupported: NotRequired[
        Annotated[
            list[str],
            Field(description="What this account cannot do. Tools for it fail here"),
        ]
    ]
    marks_written: NotRequired[
        Annotated[
            list[str],
            Field(description="The marks this account keeps, for add_keywords"),
        ]
    ]
    sending: NotRequired[
        Annotated[
            list[str],
            Field(
                description="One line per grant: to whom, how many a day, "
                "how many are left"
            ),
        ]
    ]
    warning: NotRequired[
        Annotated[
            str,
            Field(description="Set where the token may read mail and send it anywhere"),
        ]
    ]
    status: NotRequired[
        Annotated[str, Field(description="Left out while the account is connected")]
    ]
    attention: NotRequired[
        Annotated[
            str,
            Field(description="What a person has to do before its tools work again"),
        ]
    ]
    last_sync: NotRequired[str]


class Draft(TypedDict):
    """A draft in a list, or the one just written."""

    id: str
    date: str | None
    to: Annotated[str, Field(description="The recipients, in one line")]
    subject: str | None


class Drafts(TypedDict):
    """A page of drafts."""

    drafts: list[Draft]
    next_cursor: NextCursor
    note: str


class Sent(TypedDict):
    """A mail sent: its Message-ID, the copy in Sent, who refused it. Or
    one put into the outbox, not sent yet: ``queued`` with its job."""

    sent: Annotated[bool, Field(description="false: not sent, or queued and not yet")]
    message_id_header: MessageIdHeader
    sent_copy_id: NotRequired[
        Annotated[
            str, Field(description="The copy in the sent folder, for get_message")
        ]
    ]
    refused: NotRequired[
        Annotated[list[str], Field(description="Recipients the server did not take")]
    ]
    original_marked: NotRequired[
        Annotated[
            bool,
            Field(
                description="Of a reply or a forward: whether the original "
                "carries the mark now"
            ),
        ]
    ]
    queued: NotRequired[bool]
    job_id: NotRequired[JobId]
    state: NotRequired[JobState]
    due_at: NotRequired[DueAt]
    send_at: NotRequired[Annotated[str, Field(description="The time asked for")]]
    draft_id: NotRequired[DraftId]
    note: NotRequired[str]


class OutboxJob(TypedDict):
    """A send of the outbox and how it stands."""

    job_id: JobId
    state: JobState
    recipients: list[str]
    due_at: DueAt
    attempts: Annotated[int, Field(description="Tries so far")]
    draft_id: DraftId
    message_id_header: MessageIdHeader
    last_error: NotRequired[
        Annotated[str, Field(description="Why the last try failed")]
    ]
    finished_at: NotRequired[str]


class Outbox(TypedDict):
    """A page of the outbox."""

    jobs: list[OutboxJob]
    next_cursor: NextCursor
    note: str
