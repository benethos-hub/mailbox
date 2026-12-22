"""A user's name and description, at the top of the tab Settings of the
user's page (docs/mailbox-service/ui/pages.md 3). Changed by whoever may
change the user. The card posts here and not to the form Change of the
tab Rights, which rewrites the roles and grants."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ...errors import MailboxServiceError
from ...services import Users
from ..deps import Actor
from ..forms import FormError, failing, text_of
from ..navigation import settings_tab
from ..templates import back
from ..user_page import user_page

router = APIRouter()


def _field(exc: MailboxServiceError | FormError) -> str:
    """The field of the card a refusal belongs to."""
    return "description" if "description" in exc.message else "name"


@router.post("/users/{user_id}/about")
async def change_about(
    request: Request, caller: Actor, user_id: str, users: Users
) -> Response:
    form = await request.form()
    here = settings_tab(user_id)
    typed = {"name": text_of(form, "name"), "description": text_of(form, "description")}
    with failing(
        here,
        field=_field,
        again=lambda err: user_page(
            request, caller, user_id, users, about=typed, err=err
        ),
    ):
        users.update_user(
            caller,
            user_id,
            name=typed["name"],
            description=typed["description"],
        )
    return back(request, here, "Saved.")
