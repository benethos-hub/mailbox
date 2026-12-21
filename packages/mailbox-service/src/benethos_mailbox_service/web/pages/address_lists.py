"""What the two pages of addresses to fetch files from share
(docs/mailbox-service/ui/pages.md 4.2): the entries as sent, the words
after a save, and the save in two steps. Save shows what would change in
a dialog that asks the proof once, and the dialog's Save saves. An
address that breaks a rule is refused at the first step, before the
proof is asked."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable

from fastapi import Request
from fastapi.responses import HTMLResponse, Response

from ...domain.auth import Proof
from ...domain.users import AddressReview, SavedAddresses
from ...errors import MailboxServiceError
from .forms import FormError, failing
from .passkeys import Proven
from .templates import back

# The field every entry of the list is sent as, and the dialog of a save.
FIELD = "attach_urls"
DIALOG = "save-urls"

# The page with what was typed, what a save would change, and a refusal.
Page = Callable[
    [list[str], AddressReview | None, str | None],
    HTMLResponse | Awaitable[HTMLResponse],
]


async def typed_entries(request: Request) -> list[str]:
    """Each entry of the list as sent, the field of a new one among them."""
    return [str(value) for value in (await request.form()).getlist(FIELD)]


def kept_note(urls: list[str]) -> str:
    """The words after a list is saved."""
    return f"{len(urls)} kept." if urls else "None kept."


async def save_list(
    request: Request,
    confirmed: Proven,
    here: str,
    review: Callable[[list[str]], AddressReview],
    save: Callable[[list[str], Proof], Awaitable[SavedAddresses]],
    page: Page,
    done: str,
) -> Response:
    """Save's first step shows the dialog, its second saves. ``done``
    names the save in the message after it."""
    form = await request.form()
    entries = [str(value) for value in form.getlist(FIELD)]
    if form.get("step") == "review":
        with failing(here, again=lambda err: page(entries, None, err)):
            found = review(entries)
        if not found.changed:
            return back(request, here, "Nothing changed.")
        shown = page(entries, found, None)
        return await shown if inspect.isawaitable(shown) else shown
    with failing(here, again=lambda err: page(entries, _quietly(review, entries), err)):
        saved = await save(entries, confirmed.proven())
    if not saved.changed:
        return back(request, here, "Nothing changed.")
    return back(request, here, f"{done} {kept_note(saved.urls)}")


def _quietly(
    review: Callable[[list[str]], AddressReview], entries: list[str]
) -> AddressReview | None:
    """What a save would change, for the dialog shown again, or None
    where the list itself is refused."""
    try:
        return review(entries)
    except (MailboxServiceError, FormError):
        return None
