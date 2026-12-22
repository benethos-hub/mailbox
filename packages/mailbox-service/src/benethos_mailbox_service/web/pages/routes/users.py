"""Users and their passwords. A user's tokens and connected apps are in
``tokens``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import FormData

from benethos_mailbox_common.values import text

from ....common.urls import path_and_query
from ....data.models import ActivityFilter, Role
from ....domain.connect import app_hosts
from ....domain.rights import Access
from ....domain.users import (
    AddressReview,
    ConnectionService,
    UserService,
    is_template,
)
from ....errors import ConnectError, ForbiddenError
from ...services import (
    Passwords,
    Users,
    get_audit,
    get_connections,
    get_factors,
    get_passwords,
    get_roles,
    get_tokens,
)
from ..address_lists import DIALOG
from ..deps import Actor, Viewer, account_names, if_allowed
from ..editor import editor
from ..effective import view_of
from ..filters import Field, filter_bar
from ..forms import REFUSED, failing, text_of
from ..grants import (
    read_grants,
    read_service,
)
from ..refusals import in_page_words
from ..session import show_once, take_once
from ..templates import PAGE_SIZE, back, local_path, page_links, render
from ..user_settings import settings_of
from ..zone import zone_of
from . import audit as audit_routes

router = APIRouter()

# The newest activities of a user its page shows.
RECENT = 10


def _role_choices(
    request: Request, caller: Access, held: list[str], *, anyone: bool = False
) -> list[str]:
    """The roles a user may be given: every role the caller sees but a
    template, and those the user holds already, so a save keeps them.
    ``anyone``: a template some user holds stays as well, to be taken."""
    roles = get_roles(request)
    found: list[Role] = if_allowed(
        caller, "list_roles", lambda: roles.list_roles(caller), []
    )
    kept = set(held)
    if anyone:
        kept |= {
            role.id
            for role in found
            if is_template(role) and roles.holders_of(caller, role.id)
        }
    known = {role.id for role in found if not is_template(role) or role.id in kept}
    return sorted(known | set(held))


# --- users ----------------------------------------------------------------------


@router.get("/users")
async def list_users(request: Request, caller: Viewer, users: Users) -> HTMLResponse:
    roles = _role_choices(request, caller, [], anyone=True)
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


# What a batch of users did, where its word is not the action's own.
BATCH_SAID = {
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
    refused = " ".join(f"{r.name}: {in_page_words(r.reason)}" for r in done.refused)
    if refused:
        return back(request, here, None, f"Nothing changed. {refused}")
    if not done.changed:
        return back(request, here, "Nothing to change.")
    said = BATCH_SAID.get(action, "{users} " + action + "d.")
    who = text.plural(len(done.changed), "user")
    return back(request, here, said.format(users=who, role=role))


@router.get("/users/new")
async def new_user(request: Request, caller: Viewer) -> HTMLResponse:
    caller.require("create_user")
    return new_user_page(request, caller)


def new_user_page(
    request: Request,
    caller: Access,
    form: FormData | None = None,
    err: str | None = None,
    msg: str | None = None,
) -> HTMLResponse:
    """The editor of a new user, empty or as ``form`` held it."""
    typed = UserForm.of(form) if form is not None else None
    return render(
        request,
        "pages/user_new.html",
        page="users",
        status_code=REFUSED if err else 200,
        err=err,
        msg=msg,
        typed=typed,
        role_choices=_role_choices(request, caller, typed.roles if typed else []),
        can_set_password=caller.allows("set_password"),
        **editor(request, caller, [], [], form),
    )


@dataclass(frozen=True, slots=True)
class UserForm:
    """A user's editor as it was submitted."""

    name: str
    description: str
    roles: list[str]
    signs_in_to: str
    one_time: bool
    ui_sign_in: bool
    disabled: bool

    @classmethod
    def of(cls, form: FormData) -> UserForm:
        return cls(
            name=text_of(form, "name"),
            description=text_of(form, "description"),
            roles=[str(role) for role in form.getlist("roles")],
            signs_in_to=str(form.get("signs_in_to") or "api"),
            one_time="one_time" in form,
            ui_sign_in=form.get("signs_in_to") == "ui",
            disabled="disabled" in form,
        )


@dataclass(frozen=True, slots=True)
class TokenForm:
    """The fields of a new token as they were submitted."""

    name: str
    days: str

    @classmethod
    def of(cls, form: FormData) -> TokenForm:
        return cls(name=text_of(form, "name"), days=text_of(form, "days"))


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
        field=lambda exc: "description" if "description" in exc.message else None,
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


async def user_page(
    request: Request,
    caller: Access,
    user_id: str,
    users: UserService,
    *,
    form: FormData | None = None,
    token_form: FormData | None = None,
    typed_urls: list[str] | None = None,
    url_review: AddressReview | None = None,
    about: dict[str, str] | None = None,
    err: str | None = None,
    msg: str | None = None,
    first: str | None = None,
) -> HTMLResponse:
    """A user's page, at one of its tabs. With ``form`` its editor shows
    what was typed, on Rights, with ``token_form`` the fields of a new
    token do, on Access, with ``typed_urls`` the addresses and with
    ``about`` the name and description do, on Settings. Every user opens
    their own."""
    own = user_id == caller.user_id
    found = users.own_user(caller) if own else users.get_user(caller, user_id)
    typed = UserForm.of(form) if form is not None else None
    held = get_tokens(request)
    # Managing a user, its tokens too, asks for holding all its rights.
    covers = users.covers(caller, found)
    can_update = covers and caller.allows("update_user")
    tokens = (
        if_allowed(
            caller, "list_tokens", lambda: held.list_tokens(caller, user_id), None
        )
        if covers
        else None
    )
    activity = if_allowed(
        caller,
        "list_activity",
        lambda: (
            get_audit(request)
            .list_activity(
                caller, limit=RECENT, matching=ActivityFilter(user_id=user_id)
            )
            .items
        ),
        None,
    )
    return render(
        request,
        "pages/user.html",
        page="users",
        status_code=REFUSED if err else 200,
        err=err,
        msg=msg,
        typed=typed,
        typed_token=TokenForm.of(token_form) if token_form is not None else None,
        typed_about=about,
        open_dialog=DIALOG if url_review is not None else None,
        open_first=first,
        user=found,
        effective=view_of(
            users.own_rights(caller) if own else users.rights_of(caller, user_id)
        ),
        tokens=[(token, held.token_state(token)) for token in tokens or []],
        can_list_tokens=tokens is not None,
        **await _connections(get_connections(request), caller, user_id, covers),
        new_token=take_once(request, f"token:{user_id}"),
        new_password=take_once(request, f"password:{user_id}"),
        sign_in=get_passwords(request).sign_in_state(found),
        role_choices=_role_choices(
            request, caller, [*found.roles, *(typed.roles if typed else [])]
        ),
        names=account_names(request, caller),
        is_me=own,
        can_list_users=caller.allows("list_users"),
        can_update=can_update,
        **settings_of(request, caller, user_id, can_update, typed_urls, url_review),
        can_delete=covers
        and caller.allows("delete_user")
        and found.id != caller.user_id,
        can_create_token=covers and caller.allows("create_token"),
        can_revoke=covers and caller.allows("revoke_token"),
        can_set_password=covers and caller.allows("set_password"),
        can_remove_factor=covers and caller.allows("remove_second_factor"),
        can_remove_device=covers and caller.allows("remove_totp_device"),
        can_remove_passkey=covers and caller.allows("remove_passkey"),
        factor=if_allowed(
            caller,
            "get_second_factor",
            lambda: get_factors(request).of(caller, user_id),
            None,
        ),
        activity=activity,
        outcomes=audit_routes.OUTCOMES,
        activity_pages=audit_routes.record_pages(request, caller, activity or []),
        **editor(request, caller, found.service, found.grants, form),
        **_tabs(request, caller, user_id, form, token_form, typed_urls, about),
    )


async def _connections(
    held: ConnectionService, caller: Access, user_id: str, covers: bool
) -> dict[str, Any]:
    """The apps the user connected, for the section on the tab Access:
    while the service names an authorization server, to the user itself
    and to a caller who may list them and covers the user. ``away``: the
    server did not answer, the rest of the page stands."""
    shown: dict[str, Any] = {
        "connections": None,
        "connections_away": False,
        "can_end": False,
    }
    own = user_id == caller.user_id
    if not held.offered or not (own or covers):
        return shown
    try:
        found = await held.list_connections(caller, user_id)
    except ForbiddenError:
        return shown
    except ConnectError:
        return {**shown, "connections": [], "connections_away": True}
    return {
        **shown,
        "connections": [(c, app_hosts(c.app.redirects)) for c in found],
        "can_end": own or caller.allows("end_connection"),
    }


# The tabs of a user's page (docs/mailbox-service/UI.md 6.3).
TABS = (
    ("settings", "Settings"),
    ("rights", "Rights"),
    ("access", "Access"),
    ("activity", "Activity"),
)


def _tabs(
    request: Request,
    caller: Access,
    user_id: str,
    form: FormData | None,
    token_form: FormData | None,
    *typed_settings: object,
) -> dict[str, Any]:
    """The tabs the caller sees, each with its address, and the one shown:
    the one of a refused form, else the one the address names, else
    Settings on the caller's own page and Rights on another's."""
    shown = [
        (k, label, f"/ui/users/{user_id}?tab={k}")
        for k, label in TABS
        if k != "activity" or caller.allows("list_activity")
    ]
    keys = [key for key, _, _ in shown]
    wanted = request.query_params.get("tab", "")
    first = "settings" if user_id == caller.user_id else "rights"
    tab = wanted if wanted in keys else first
    if form is not None:
        tab = "rights"
    elif token_form is not None:
        tab = "access"
    elif any(typed is not None for typed in typed_settings):
        tab = "settings"
    return {"tabs_shown": shown, "tab": tab}


def access_tab(user_id: str) -> str:
    """The tab of a user's page with its password, factor and tokens."""
    return f"/ui/users/{user_id}?tab=access"


def rights_tab(user_id: str) -> str:
    """The tab of a user's page with its roles and grants, the form Change."""
    return f"/ui/users/{user_id}?tab=rights"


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
        await users.delete_user(caller, user_id)
    return back(request, "/ui/users", "User deleted, and its tokens with it.")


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
        return back(request, here, error="The two passwords differ.")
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
