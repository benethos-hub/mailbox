"""The page of a user and of a new one (docs/mailbox-service/ui/pages.md),
as every route that comes back to it renders it: what the caller may see
and do there, and what was typed into a form that was refused."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from starlette.datastructures import FormData

from ...data.models import ActivityFilter, Role
from ...domain.connect import app_hosts
from ...domain.rights import Access
from ...domain.users import AddressReview, ConnectionService, UserService, is_template
from ...errors import ConnectError, ForbiddenError
from ..services import (
    get_audit,
    get_connections,
    get_factors,
    get_passwords,
    get_roles,
    get_tokens,
)
from .activity_links import OUTCOMES, record_pages
from .address_lists import DIALOG
from .deps import account_names, if_allowed
from .editor import editor
from .effective import view_of
from .forms import REFUSED, text_of
from .navigation import user_tab
from .session import take_once
from .templates import render
from .user_settings import settings_of

# The newest activities of a user its page shows.
RECENT = 10


def role_choices(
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
        role_choices=role_choices(request, caller, typed.roles if typed else []),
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
        role_choices=role_choices(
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
        outcomes=OUTCOMES,
        activity_pages=record_pages(request, caller, activity or []),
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
    typed_urls: list[str] | None,
    about: dict[str, str] | None,
) -> dict[str, Any]:
    """The tabs the caller sees, each with its address, and the one shown:
    the one of a refused form, else the one the address names, else
    Settings on the caller's own page and Rights on another's."""
    shown = [
        (k, label, user_tab(user_id, k))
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
    elif typed_urls is not None or about is not None:
        tab = "settings"
    return {"tabs_shown": shown, "tab": tab}
