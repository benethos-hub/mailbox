"""A role loaded into the rights of a user's form (PERMISSIONS.md 8.7):
its grants added as rows without their accounts, its service rights
ticked. A post of the form, so what was typed stays without the script.
Nothing is stored and no proof is asked: the form's Save does both."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ....data.models import Role
from ....domain.rights import Access
from ...services import Users, get_roles
from ..deps import Actor
from ..forms import failing, text_of
from ..grants import with_role
from .users import new_user_page, user_page

router = APIRouter()


@router.post("/users/new/load")
async def load_into_new_user(request: Request, caller: Actor) -> HTMLResponse:
    caller.require("create_user")
    form = await request.form()
    role = _role(request, caller, text_of(form, "load"), "/ui/users/new")
    return new_user_page(request, caller, with_role(form, role), msg=loaded(role))


@router.post("/users/{user_id}/load")
async def load_into_user(
    request: Request, caller: Actor, user_id: str, users: Users
) -> HTMLResponse:
    form = await request.form()
    role = _role(request, caller, text_of(form, "load"), f"/ui/users/{user_id}")
    return await user_page(
        request, caller, user_id, users, form=with_role(form, role), msg=loaded(role)
    )


def _role(request: Request, caller: Access, role_id: str, back: str) -> Role:
    """The role to load, as the caller may read it."""
    with failing(back):
        return get_roles(request).get_role(caller, role_id)


def loaded(role: Role) -> str:
    """What the page says after a load."""
    return (
        f"The role {role.id} is loaded: its grants are added below without "
        "their accounts, and its service rights are ticked. Choose the "
        "accounts of each grant and check its folders. Nothing is stored "
        "before you save."
    )
