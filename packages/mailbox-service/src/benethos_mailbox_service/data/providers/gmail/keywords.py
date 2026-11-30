"""Keywords as labels. Gmail keeps no keywords of its own: a keyword is a
label below the label ``Keywords``, such as ``Keywords/invoice``. Neither
``Keywords`` nor a label below it is a folder, so a move leaves them on
a message. Gmail compares label names without case, and so does this
module (UNIFORM 6.3). A keyword is spelled as its label is."""

from __future__ import annotations

from ....errors import BadRequestError, ConflictError
from ...models import Mark, MessageUpdate, as_keyword
from .api import GmailApi
from .shapes import Label

# The label the keywords sit below. Fixed: a setting would leave the
# keywords of a mailbox behind when it changed.
PARENT = "Keywords"
_PARENT = PARENT.lower()
_BELOW = f"{_PARENT}/"
_MARKS = frozenset(m.value for m in Mark)


def is_keyword_place(label: Label) -> bool:
    """Whether ``label`` is ``Keywords`` or below it: no folder."""
    name = (label.name or "").lower()
    return label.type == "user" and (name == _PARENT or name.startswith(_BELOW))


def is_parent(label: Label) -> bool:
    return label.type == "user" and (label.name or "").lower() == _PARENT


def is_parent_name(name: str) -> bool:
    """Whether a folder of this name at the top would be ``Keywords``."""
    return name.lower() == _PARENT


def keyword_of(label: Label) -> str | None:
    """The keyword a label below ``Keywords`` holds. A label named like a
    mark is none: Gmail sets no mark (UNIFORM 6.4), so one made by hand
    would read as a mark the account does not keep."""
    if not is_keyword_place(label) or is_parent(label):
        return None
    found = as_keyword((label.name or "")[len(_BELOW) :])
    if not found or found.lower() in _MARKS:
        return None
    return found


def keywords(labels: list[Label]) -> dict[str, str]:
    """The labels that hold a keyword: their ids and keywords."""
    return {
        label.id: keyword
        for label in labels
        if (keyword := keyword_of(label)) is not None
    }


def label_name(keyword: str) -> str:
    return f"{PARENT}/{keyword}"


def wanted(changes: MessageUpdate) -> dict[str, str]:
    """The keywords ``changes`` put on, by their lower case, the marks
    left out: Gmail keeps those as labels of its own or not at all. A
    note a server keeps for itself is no keyword (UNIFORM 6.2): it is
    left out as IMAP leaves it, and makes no label."""
    found: dict[str, str] = {}
    for keyword in [*(changes.keywords or []), *(changes.add_keywords or [])]:
        if keyword.lower() not in _MARKS and as_keyword(keyword) is not None:
            found.setdefault(keyword.lower(), keyword)
    return found


async def make_missing(api: GmailApi, changes: MessageUpdate) -> None:
    """The labels of the keywords ``changes`` put on that the mailbox has
    not yet, made before the messages change, ``Keywords`` first so that
    Gmail shows them inside it. Once for a request, not for each message.
    A label another request made meanwhile is taken as made."""
    asked = wanted(changes)
    for keyword in asked.values():
        if keyword != keyword.rstrip():
            raise BadRequestError(
                "a keyword on gmail ends in no space: gmail cuts it off its label"
            )
    labels = await api.labels()
    have = {(label.name or "").lower() for label in labels}
    missing = [k for k in asked.values() if label_name(k).lower() not in have]
    if not missing:
        return
    names = [label_name(k) for k in missing]
    if _PARENT not in have:
        names.insert(0, PARENT)
    try:
        for name in names:
            await _make(api, name)
    finally:
        api.forget()


async def _make(api: GmailApi, name: str) -> None:
    """A label shown in the list of labels and on the mail, as a person
    sees a category in Outlook."""
    try:
        await api.call(
            "POST",
            "/labels",
            json_body={
                "name": name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            },
        )
    except ConflictError:
        return
