"""The caller, users, their tokens and connected apps, and roles."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from ....data.models import ApiToken, Page, Role, SecondFactor, User
from ....domain.rights import permissions
from ....domain.users import PasswordService, TokenService
from ..deps import (
    Caller,
    Connections,
    Factors,
    Limit,
    PasskeyDevices,
    Passwords,
    Roles,
    Tokens,
    TotpDevices,
    Users,
)
from ..schemas import (
    ConnectionInfo,
    Me,
    PasswordSet,
    PasswordSetResult,
    PermissionCatalogue,
    RoleCreate,
    RoleReplace,
    TokenCreate,
    TokenCreated,
    TokenInfo,
    UserCreate,
    UserInfo,
    UserUpdate,
)

# The caller itself and the catalogue of rights: every token may ask.
caller_router = APIRouter(tags=["users"])
# Users, their tokens and passwords, roles.
router = APIRouter(tags=["users"])


@caller_router.get("/me")
async def get_me(caller: Caller, users: Users) -> Me:
    return Me.model_validate(users.me(caller), from_attributes=True)


@caller_router.get("/permissions")
async def list_permissions(caller: Caller) -> PermissionCatalogue:
    return PermissionCatalogue(
        groups={group: list(ops) for group, ops in permissions.GROUPS.items()},
        service=list(permissions.SERVICE_GROUPS),
    )


@router.get("/users")
async def list_users(
    caller: Caller,
    users: Users,
    passwords: Passwords,
    name: Annotated[
        str | None,
        Query(description="Part of the name or the description, regardless of case"),
    ] = None,
    role: Annotated[str | None, Query(description="A role the user holds")] = None,
    disabled: bool | None = None,
    ui_sign_in: Annotated[
        bool | None,
        Query(description="`false`: the API users, who work with tokens only"),
    ] = None,
    limit: Limit = 50,
    cursor: str | None = None,
) -> Page[UserInfo]:
    """Every user, by name regardless of case. The filter parameters
    narrow the list together, before it is paged."""
    found = users.page_users(
        caller,
        limit=limit,
        cursor=cursor,
        name=name,
        role=role,
        disabled=disabled,
        ui_sign_in=ui_sign_in,
    )
    return Page[UserInfo](
        items=[_user(passwords, user) for user in found.items],
        next_cursor=found.next_cursor,
    )


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    data: UserCreate, caller: Caller, users: Users, passwords: Passwords
) -> UserInfo:
    made = users.create_user(
        caller,
        data.name,
        data.roles,
        data.grants,
        service=data.service,
        ui_sign_in=data.ui_sign_in,
        description=data.description,
    )
    return _user(passwords, made)


@router.get("/users/{user_id}")
async def get_user(
    user_id: str, caller: Caller, users: Users, passwords: Passwords
) -> UserInfo:
    return _user(passwords, users.get_user(caller, user_id))


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    data: UserUpdate,
    caller: Caller,
    users: Users,
    passwords: Passwords,
) -> UserInfo:
    """Change a user: a field left out stays as it is. Refused with `403`
    for a caller that came through a connected app that switches
    `ui_sign_in` off."""
    changed = users.update_user(
        caller,
        user_id,
        name=data.name,
        roles=data.roles,
        service=data.service,
        grants=data.grants,
        disabled=data.disabled,
        ui_sign_in=data.ui_sign_in,
        description=data.description,
    )
    return _user(passwords, changed)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: str, caller: Caller, users: Users) -> None:
    await users.delete_user(caller, user_id)


@router.post("/users/{user_id}/password")
async def set_password(
    user_id: str, data: PasswordSet, caller: Caller, passwords: Passwords
) -> PasswordSetResult:
    """Give a user with UI sign-in a password, which it must change at its
    next sign-in. Without one in the request the service makes a one-time
    password and answers it, this once. Whoever sets a password can sign
    in as that user: the caller must hold every right the user holds.
    Refused for the caller itself and for an API user (`409`), and with
    `403` for a caller that came through a connected app."""
    new = data.password.get_secret_value() if data.password is not None else None
    password = await passwords.set_password(caller, user_id, new)
    return PasswordSetResult(password=password)


@router.get("/users/{user_id}/second-factor")
async def get_second_factor(
    user_id: str, caller: Caller, factors: Factors
) -> SecondFactor:
    """A user's second factor: the devices of each method, authenticator
    apps (TOTP) and passkeys, and how many recovery codes are left. Never
    a secret or a key. The user adds a device in the UI."""
    return factors.of(caller, user_id)


@router.delete("/users/{user_id}/second-factor", status_code=status.HTTP_204_NO_CONTENT)
async def remove_second_factor(user_id: str, caller: Caller, factors: Factors) -> None:
    """Remove a user's whole second factor: every method and the recovery
    codes. It signs in to the UI with its password alone until it adds a
    device again, and its sessions end. The caller must hold every right
    the user holds. `404` when the user has none, `409` for the caller
    itself, who removes its own in the UI with a code. Refused with `403`
    for a caller that came through a connected app."""
    factors.remove(caller, user_id)


@router.delete(
    "/users/{user_id}/second-factor/totp/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_totp_device(
    user_id: str, device_id: str, caller: Caller, totp: TotpDevices
) -> None:
    """Remove one TOTP device, an authenticator app, of a user's second
    factor: its codes work no more, and the user's sessions end. With the
    last device the second factor is off and the recovery codes go too.
    The caller must hold every right the user holds. `404` for a device
    the user does not have, `409` for the caller itself. Refused with
    `403` for a caller that came through a connected app."""
    totp.remove_device(caller, user_id, device_id)


@router.delete(
    "/users/{user_id}/second-factor/passkeys/{passkey_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_passkey(
    user_id: str, passkey_id: str, caller: Caller, passkeys: PasskeyDevices
) -> None:
    """Remove one passkey of a user's second factor: it signs in no more,
    and the user's sessions end. With the last device of every method the
    second factor is off and the recovery codes go too. The caller must
    hold every right the user holds. `404` for a passkey the user does not
    have, `409` for the caller itself. Refused with `403` for a caller
    that came through a connected app."""
    passkeys.remove_passkey(caller, user_id, passkey_id)


@router.get("/users/{user_id}/tokens")
async def list_tokens(user_id: str, caller: Caller, tokens: Tokens) -> list[TokenInfo]:
    return [_info(tokens, t) for t in tokens.list_tokens(caller, user_id)]


@router.post("/users/{user_id}/tokens", status_code=status.HTTP_201_CREATED)
async def create_token(
    user_id: str, data: TokenCreate, caller: Caller, tokens: Tokens
) -> TokenCreated:
    """Make an API token for a user. Its plain value is in this answer
    alone. Refused with `403` for a caller that came through a connected
    app."""
    issued = tokens.create_token(caller, user_id, data.name, data.expires_at)
    info = _info(tokens, issued.token)
    return TokenCreated(**info.model_dump(), token=issued.plain)


@router.delete("/users/{user_id}/tokens/{token_id}", status_code=204)
async def revoke_token(
    user_id: str, token_id: str, caller: Caller, tokens: Tokens
) -> None:
    """Ends the token at once. It stays in the user's list with its
    `revoked_at`, so a revoked token can still be told from one that
    never was."""
    tokens.revoke_token(caller, user_id, token_id)


@router.get("/roles")
async def list_roles(caller: Caller, roles: Roles) -> list[Role]:
    return roles.list_roles(caller)


@router.post("/roles", status_code=status.HTTP_201_CREATED)
async def create_role(data: RoleCreate, caller: Caller, roles: Roles) -> Role:
    return roles.create_role(caller, data.id, data.grants, data.service)


@router.get("/roles/{role_id}")
async def get_role(role_id: str, caller: Caller, roles: Roles) -> Role:
    return roles.get_role(caller, role_id)


@router.put("/roles/{role_id}")
async def replace_role(
    role_id: str, data: RoleReplace, caller: Caller, roles: Roles
) -> Role:
    return roles.replace_role(caller, role_id, data.grants, data.service)


@router.delete("/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(role_id: str, caller: Caller, roles: Roles) -> None:
    roles.delete_role(caller, role_id)


def _user(passwords: PasswordService, user: User) -> UserInfo:
    """A user as the API shows it: with how it signs in to the UI."""
    return UserInfo.of(user, passwords.sign_in_state(user))


@router.get("/users/{user_id}/connections")
async def list_connections(
    user_id: str,
    caller: Caller,
    connections: Connections,
    limit: Limit = 50,
    cursor: str | None = None,
) -> Page[ConnectionInfo]:
    """The apps the user connected through the authorization server, by
    name regardless of case. Not found while the service names no
    authorization server."""
    found = await connections.page_connections(
        caller, user_id, limit=limit, cursor=cursor
    )
    return Page[ConnectionInfo](
        items=[ConnectionInfo.of(c) for c in found.items],
        next_cursor=found.next_cursor,
    )


@router.delete("/users/{user_id}/connections/{app_id}", status_code=204)
async def end_connection(
    user_id: str, app_id: str, caller: Caller, connections: Connections
) -> None:
    """End the connection: the app's tokens are refused at once, and the
    sends it left waiting in the outbox are cancelled. Not found while
    the service names no authorization server."""
    await connections.end_connection(caller, user_id, app_id)


def _info(tokens: TokenService, token: ApiToken) -> TokenInfo:
    """A token as the API shows it: never its hash, with its state."""
    return TokenInfo.of(token, tokens.token_state(token))
