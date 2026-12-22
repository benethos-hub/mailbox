"""Changing messages: flags, moving, deleting, one or many at a time."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import ValidationError
from starlette.datastructures import FormData

from benethos_mailbox_common.values import text

from ....data.models import MessageBatch, MessageUpdate
from ...services import Mailbox
from ..deps import Actor
from ..forms import FormError, failing, first_problem, model_of, text_of, texts_of
from ..navigation import mail_url, message_url
from ..refusals import in_page_words, sentence
from ..templates import back, local_path

router = APIRouter()


def _at(account_id: str, message_id: str, form: FormData) -> str:
    """The message's page again, with the list it was opened from."""
    return message_url(account_id, message_id, text_of(form, "list", strip=False))


@dataclass(frozen=True, slots=True)
class BatchAction:
    """The batch one entry of the list's action menu is."""

    action: Literal["update", "delete"]
    done: str
    changes: MessageUpdate | None = None
    permanent: bool = False


BATCH_ACTIONS = {
    "read": BatchAction("update", "marked read", MessageUpdate(unread=False)),
    "unread": BatchAction("update", "marked unread", MessageUpdate(unread=True)),
    "star": BatchAction("update", "starred", MessageUpdate(starred=True)),
    "unstar": BatchAction("update", "unstarred", MessageUpdate(starred=False)),
    "trash": BatchAction("delete", "moved to the trash"),
    "delete": BatchAction("delete", "deleted for good", permanent=True),
}


@router.post("/accounts/{account_id}/mail/{message_id}/flags")
async def set_flags(
    request: Request, caller: Actor, account_id: str, message_id: str, mailbox: Mailbox
) -> Response:
    form = await request.form()
    here = _at(account_id, message_id, form)
    changes = MessageUpdate(
        unread=form["unread"] == "1" if "unread" in form else None,
        starred=form["starred"] == "1" if "starred" in form else None,
    )
    with failing(here):
        await mailbox.update_message(caller, account_id, message_id, changes)
    return back(request, here)


KEYWORD_RULE = "A keyword is up to 100 characters on one line, not starting with \\."


@router.post("/accounts/{account_id}/mail/{message_id}/keywords")
async def keywords(
    request: Request, caller: Actor, account_id: str, message_id: str, mailbox: Mailbox
) -> Response:
    """Add a keyword or remove one. The others stay as the message has
    them, those of the mail protocol among them."""
    form = await request.form()
    here = _at(account_id, message_id, form)
    adding = text_of(form, "add")
    removing = text_of(form, "remove", strip=False)
    with failing(here, typed={"keyword": adding}):
        if adding.startswith("$"):
            raise FormError(
                "Keywords starting with $ belong to the mail protocol.", "add_keywords"
            )
        if adding:
            fields = {"add_keywords": [adding]}
        elif removing:
            fields = {"remove_keywords": [removing]}
        else:
            raise FormError("Type a keyword.", "add_keywords")
        changes = model_of(MessageUpdate, fields, message=KEYWORD_RULE)
        await mailbox.update_message(caller, account_id, message_id, changes)
    return back(request, here)


@router.post("/accounts/{account_id}/mail/{message_id}/move")
async def move(
    request: Request, caller: Actor, account_id: str, message_id: str, mailbox: Mailbox
) -> Response:
    form = await request.form()
    here = _at(account_id, message_id, form)
    folder = text_of(form, "folder", strip=False)
    if not folder:
        return back(request, here, error="Choose a folder.")
    with failing(here):
        await mailbox.update_message(
            caller, account_id, message_id, MessageUpdate(folder_ids=[folder])
        )
    # The id stays when a message moves.
    return back(request, here, "Moved.")


@router.post("/accounts/{account_id}/mail/{message_id}/delete")
async def delete(
    request: Request, caller: Actor, account_id: str, message_id: str, mailbox: Mailbox
) -> Response:
    form = await request.form()
    permanent = form.get("permanent") == "1"
    listing = local_path(text_of(form, "back", strip=False), mail_url(account_id))
    # On to the next message of the list it was opened from, if any.
    listing = local_path(text_of(form, "next", strip=False), listing)
    with failing(_at(account_id, message_id, form)):
        await mailbox.delete_message(caller, account_id, message_id, permanent)
    return back(
        request, listing, "Deleted for good." if permanent else "Moved to the trash."
    )


@router.post("/accounts/{account_id}/mail/batch")
async def batch(
    request: Request, caller: Actor, account_id: str, mailbox: Mailbox
) -> Response:
    """The action menu above a list, for the messages ticked in it."""
    form = await request.form()
    listing = local_path(text_of(form, "back", strip=False), mail_url(account_id))
    ids = texts_of(form, "ids")
    action = text_of(form, "action", strip=False)
    if not ids:
        return back(request, listing, error="Tick at least one message.")
    said = "moved" if action == "move" else ""
    try:
        if action == "move":
            folder = text_of(form, "folder", strip=False)
            if not folder:
                return back(request, listing, error="Choose a folder to move to.")
            request_batch = MessageBatch(
                ids=ids,
                action="update",
                changes=MessageUpdate(folder_ids=[folder]),
            )
        elif action in BATCH_ACTIONS:
            chosen = BATCH_ACTIONS[action]
            said = chosen.done
            request_batch = MessageBatch(
                ids=ids,
                action=chosen.action,
                changes=chosen.changes,
                permanent=chosen.permanent,
            )
        else:
            return back(request, listing, error="Choose an action.")
    except ValidationError as exc:
        problem = first_problem(exc, {"ids": "Ticked messages"})
        return back(request, listing, error=sentence(problem))
    with failing(listing):
        result = await mailbox.batch_messages(caller, account_id, request_batch)
    failed = [r for r in result.results if not r.ok]
    went = len(result.results) - len(failed)
    done = f"{text.plural(went, 'message')} {said}." if went else None
    if not failed:
        return back(request, listing, done)
    # Each reason once, in the page's words, without the ids.
    reasons = {in_page_words(r.error.message) for r in failed if r.error is not None}
    error = f"{text.plural(len(failed), 'message')} not {said}. "
    return back(request, listing, done, error=error + " ".join(sorted(reasons)))
