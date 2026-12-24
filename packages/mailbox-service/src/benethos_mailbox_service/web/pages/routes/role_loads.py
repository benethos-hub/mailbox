"""A role loaded into a form of rights, of a user or of a new role
(PERMISSIONS.md 8.7): its grants added as rows without their accounts,
its service rights ticked. A post of the form, so what was typed stays
without the script. Nothing is stored and no proof is asked: the form's
own button does both. The id of a new role is typed, not taken over."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.datastructures import FormData

from ....data.models import Role
from ....domain.rights import Access
from ...services import Users, get_roles
from ..deps import Actor
from ..forms import Again, failing, text_of
from ..grants import ROLE_TEMPLATES, with_role, with_template
from ..navigation import rights_tab
from ..user_page import new_user_page, user_page
from .roles import new_role_page

router = APIRouter()


@router.post("/users/new/load")
async def load_into_new_user(request: Request, caller: Actor) -> HTMLResponse:
    caller.require("create_user")
    form = await request.form()

    def again(err: str) -> Response:
        return new_user_page(request, caller, form, err)

    role = _role(request, caller, form, "/ui/users/new", again)
    return new_user_page(
        request, caller, with_role(form, role), msg=loaded(role, "Create")
    )


@router.post("/users/{user_id}/load")
async def load_into_user(
    request: Request, caller: Actor, user_id: str, users: Users
) -> HTMLResponse:
    form = await request.form()

    async def again(err: str) -> Response:
        return await user_page(request, caller, user_id, users, form=form, err=err)

    role = _role(request, caller, form, rights_tab(user_id), again)
    return await user_page(
        request, caller, user_id, users, form=with_role(form, role), msg=loaded(role)
    )


@router.post("/roles/new/load")
async def load_into_new_role(request: Request, caller: Actor) -> HTMLResponse:
    caller.require("create_role")
    form = await request.form()

    def again(err: str) -> Response:
        return new_role_page(request, caller, form, err)

    role = _role(request, caller, form, "/ui/roles/new", again)
    return new_role_page(
        request, caller, with_role(form, role), msg=loaded(role, "Create", True)
    )


@router.post("/roles/new/fill")
async def fill_new_role(request: Request, caller: Actor) -> HTMLResponse:
    """A template of the code added to the form of a new role, as an
    import adds a role: what was typed stays."""
    caller.require("create_role")
    form = await request.form()
    template = ROLE_TEMPLATES.get(text_of(form, "fill"))
    if template is None:
        return new_role_page(request, caller, form)
    return new_role_page(
        request,
        caller,
        with_template(form, template),
        msg=(
            f"The template {template.title} is added: its grants below, its "
            "service rights ticked. Choose the accounts of each grant, or none "
            "for a template. Nothing is stored before Create."
        ),
    )


@router.post("/roles/new/empty")
async def empty_new_role(caller: Actor) -> RedirectResponse:
    """The form of a new role emptied: what was typed is dropped."""
    caller.require("create_role")
    return RedirectResponse("/ui/roles/new", status_code=303)


def _role(
    request: Request, caller: Access, form: FormData, back: str, again: Again
) -> Role:
    """The role to load, as the caller may read it. Where it cannot be
    read, such as one deleted meanwhile, ``again`` shows the form as it
    was sent."""
    with failing(back, again=again):
        return get_roles(request).get_role(caller, text_of(form, "load"))


def loaded(role: Role, button: str = "Save", into_role: bool = False) -> str:
    """What the page says after a load, before the form's ``button``. In
    a role a grant may stay without an account."""
    accounts = "or none for a template, " if into_role else ""
    return (
        f"The role {role.id} is loaded: its grants are added below without "
        "their accounts, and its service rights are ticked. Choose the "
        f"accounts of each grant, {accounts}and check its folders. Nothing is "
        f"stored before {button}."
    )
