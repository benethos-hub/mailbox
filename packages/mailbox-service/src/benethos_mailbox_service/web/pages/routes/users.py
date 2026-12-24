"""Users and their passwords. A user's tokens and connected apps are in
``tokens``."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response

from benethos_mailbox_common.values import text

from ....common.urls import path_and_query
from ...services import (
    Passwords,
    Users,
)
from ..deps import Actor, Viewer, account_names
from ..filters import Field, filter_bar
from ..forms import failing
from ..grants import (
    read_grants,
    read_service,
)
from ..navigation import access_tab, rights_tab
from ..refusals import in_page_words
from ..session import Left, show_once
from ..templates import PAGE_SIZE, back, local_path, page_links, render
from ..user_page import UserForm, new_user_page, role_choices, user_page
from ..zone import zone_of

router = APIRouter()

# --- users ----------------------------------------------------------------------


@router.get("/users")
async def list_users(request: Request, caller: Viewer, users: Users) -> HTMLResponse:
    roles = role_choices(request, caller, [], anyone=True)
    bar = filter_bar(
        request,
        (
            Field("role", "Role", "select", [(r, r) for r in roles]),
            Field("disabled", "disabled", "flag"),
            Field("api_only", "API only", "flag"),
        ),
        search=Field("name", "Name or description"),
    )
    found = users.page_users(
        caller,
        limit=PAGE_SIZE,
        cursor=request.query_params.get("cursor"),
        name=bar.value("name") or None,
        role=bar.value("role") or None,
        disabled=True if bar.value("disabled") else None,
        ui_sign_in=False if bar.value("api_only") else None,
    )
    return render(
        request,
        "pages/users.html",
        page="users",
        bar=bar,
        users=found.items,
        pages=page_links(request, found.next_cursor),
        names=account_names(request, caller),
        can_create=caller.allows("create_user"),
        can_batch=caller.allows("update_user"),
        role_choices=roles,
        here=path_and_query(str(request.url)),
    )


# What a batch of users did, by its action.
BATCH_SAID = {
    "disable": "{users} disabled.",
    "enable": "{users} enabled.",
    "give_role": "The role {role} given to {users}.",
    "take_role": "The role {role} taken from {users}.",
}


@router.post("/users/batch")
async def change_users(
    request: Request,
    caller: Actor,
    users: Users,
    user: Annotated[list[str] | None, Form()] = None,
    action: Annotated[str, Form()] = "",
    role: Annotated[str, Form()] = "",
    back_to: Annotated[str, Form(alias="back")] = "",
) -> Response:
    """One change to every ticked user: disable, enable, give or take a
    role. All or nothing: what the caller may not do to a user is named,
    and nothing is done."""
    here = local_path(back_to, "/ui/users")
    with failing(here):
        done = users.change_users(caller, user or [], action, role or None)
    refused = [f"{r.name}: {in_page_words(r.reason)}" for r in done.refused]
    if done.gone:
        who = (
            "One of the ticked users does"
            if done.gone == 1
            else (f"{done.gone} of the ticked users do")
        )
        refused.append(f"{who} not exist, or no longer.")
    if refused:
        return back(request, here, None, f"Nothing changed. {' '.join(refused)}")
    if not done.changed:
        return back(request, here, "Nothing to change.")
    who = text.plural(len(done.changed), "user")
    return back(request, here, BATCH_SAID[action].format(users=who, role=role))


@router.get("/users/new")
async def new_user(request: Request, caller: Viewer) -> HTMLResponse:
    caller.require("create_user")
    return new_user_page(request, caller)


@router.post("/users")
async def create_user(
    request: Request, caller: Actor, users: Users, passwords: Passwords
) -> Response:
    form = await request.form()
    typed = UserForm.of(form)
    ui_sign_in = typed.signs_in_to == "ui"
    with failing(
        "/ui/users/new",
        again=lambda err: new_user_page(request, caller, form, err),
    ):
        user = users.create_user(
            caller,
            typed.name,
            typed.roles,
            read_grants(form, zone_of(request)),
            service=read_service(form),
            ui_sign_in=ui_sign_in,
            description=typed.description,
        )
    here = rights_tab(user.id)
    if ui_sign_in and typed.one_time:
        with failing(here, f"{user.name} created, but no password: "):
            password = await passwords.one_time_password(caller, user.id)
        # Shown on the next page, once, and never in the URL.
        show_once(request, f"password:{user.id}", password)
    if not ui_sign_in and caller.allows("create_token"):
        # An API user signs in with a token alone: it lands where one is made.
        made = f"{user.name} created. It has no token yet: make one below."
        return back(request, access_tab(user.id), made)
    return back(request, here, f"{user.name} created.")


@router.get("/users/{user_id}")
async def user(
    request: Request, caller: Viewer, user_id: str, users: Users
) -> HTMLResponse:
    return await user_page(request, caller, user_id, users)


@router.post("/users/{user_id}")
async def update_user(
    request: Request, caller: Actor, user_id: str, users: Users
) -> Response:
    form = await request.form()
    here = rights_tab(user_id)
    typed = UserForm.of(form)
    # The choice of the sign-in changes something only where the page
    # showed it: not on the own page, since nobody takes its own sign-in.
    ui_sign_in = typed.ui_sign_in if "signs_in_to" in form else None
    with failing(
        here,
        again=lambda err: user_page(
            request, caller, user_id, users, form=form, err=err
        ),
    ):
        users.update_user(
            caller,
            user_id,
            roles=typed.roles,
            service=read_service(form),
            grants=read_grants(form, zone_of(request)),
            disabled=typed.disabled,
            ui_sign_in=ui_sign_in,
        )
    return back(request, here, "Saved.")


@router.post("/users/{user_id}/delete")
async def delete_user(
    request: Request, caller: Actor, user_id: str, users: Users
) -> Response:
    with failing(rights_tab(user_id)):
        webhooks = await users.delete_user(caller, user_id)
    hooks = f" and {text.plural(webhooks, 'webhook')}" if webhooks else ""
    return back(request, "/ui/users", f"User deleted, with its tokens{hooks}.")


# --- password -------------------------------------------------------------------


@router.post("/users/{user_id}/password")
async def set_password(
    request: Request,
    caller: Actor,
    user_id: str,
    passwords: Passwords,
    new_password: Annotated[str, Form()] = "",
    repeat_password: Annotated[str, Form()] = "",
) -> Response:
    here = access_tab(user_id)
    if new_password != repeat_password:
        differ = "The two new passwords differ."
        return back(request, here, left=Left(error=differ, field="repeat_password"))
    with failing(here):
        await passwords.set_password(caller, user_id, new_password)
    return back(request, here, "Password set. It must be changed at the next sign-in.")


@router.post("/users/{user_id}/one-time")
async def one_time_password(
    request: Request, caller: Actor, user_id: str, passwords: Passwords
) -> Response:
    """A password the service makes, shown once on the next page."""
    here = access_tab(user_id)
    with failing(here):
        password = await passwords.one_time_password(caller, user_id)
    show_once(request, f"password:{user_id}", password)
    return back(request, here, "One-time password made.")
